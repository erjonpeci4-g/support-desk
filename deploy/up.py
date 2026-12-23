"""The full setup on a local Kubernetes cluster. Needs Docker and kubectl; downloads kind, Argo Rollouts and KEDA into tools/ the first time.

python -m deploy.up                 cluster, controllers, the desk, Prometheus, Grafana, Jaeger (the models run beside it: python -m deploy.models)
python -m deploy.up release v2      builds the code as it is now and releases it through the canary
python -m deploy.up release bad '{"small": -1, "ready": 0.05}'    a release with other settings, to see it taken back
python -m deploy.up down            removes the cluster
"""
import json
import os
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOLS = ROOT / "tools"
WIN = sys.platform == "win32"
KIND = TOOLS / ("kind.exe" if WIN else "kind")
GH = "https://github.com"
KIND_URL = f"{GH}/kubernetes-sigs/kind/releases/download/v0.33.0/kind-" + ("windows-amd64" if WIN else "darwin-arm64" if sys.platform == "darwin" else "linux-amd64")
YAML = {"rollouts.yaml": f"{GH}/argoproj/argo-rollouts/releases/download/v1.11.0/install.yaml", "keda.yaml": f"{GH}/kedacore/keda/releases/download/v2.21.2/keda-2.21.2.yaml"}
IMAGES = ["prom/prometheus:v3.17.0", "valkey/valkey:9.2.2-alpine", "jaegertracing/jaeger:2.23.0", "quay.io/argoproj/argo-rollouts:v1.11.0",
          "ghcr.io/kedacore/keda:2.21.2", "ghcr.io/kedacore/keda-metrics-apiserver:2.21.2", "ghcr.io/kedacore/keda-admission-webhooks:2.21.2"]
CTX = ["--context", "kind-support-desk"]
os.environ["KUBECONFIG"] = str(TOOLS / "kubeconfig")  # its own file, so your own clusters stay as they are


def sh(*cmd, **k):
    print("$", " ".join(map(str, cmd))[:160], flush=True)
    return subprocess.run([str(c) for c in cmd], check=k.pop("check", True), cwd=ROOT, **k)


def kubectl(*a, **k):
    return sh("kubectl", *CTX, *a, **k)


def fetch(path, url):
    if not path.exists():
        path.parent.mkdir(exist_ok=True)
        print("downloading", url)
        with urllib.request.urlopen(url) as r, open(path.with_suffix(".part"), "wb") as f:
            shutil.copyfileobj(r, f)
        path.with_suffix(".part").replace(path)
        path.chmod(0o755)


def image(version):
    sh("docker", "build", "-q", "--build-arg", f"VERSION={version}", "-t", f"support-desk:{version}", ".")
    load(f"support-desk:{version}")


def load(name):
    """Through a file for one platform: 'kind load docker-image' trips over images that were pulled for one platform only."""
    tar = TOOLS / "image.tar"
    sh("docker", "save", "--platform", "linux/amd64", "-o", tar, name)
    sh(KIND, "load", "image-archive", tar, "--name", "support-desk")
    tar.unlink()


def up():
    fetch(KIND, KIND_URL)
    for f, url in YAML.items():
        fetch(TOOLS / f, url)
    have = subprocess.run([str(KIND), "get", "clusters"], capture_output=True, text=True).stdout.split()
    if "support-desk" not in have:
        sh(KIND, "create", "cluster", "--config", "deploy/kind.yaml", "--wait", "120s")
    for i in IMAGES:
        if subprocess.run(["docker", "image", "inspect", i], capture_output=True).returncode:
            sh("docker", "pull", "-q", i)
        load(i)
    sh("docker", "build", "-q", "-t", "support-desk-grafana:13.4", "deploy/grafana")
    load("support-desk-grafana:13.4")
    image("v1")
    kubectl("create", "namespace", "argo-rollouts", check=False)
    kubectl("apply", "--server-side", "-n", "argo-rollouts", "-f", TOOLS / "rollouts.yaml", stdout=subprocess.DEVNULL)
    kubectl("apply", "--server-side", "-f", TOOLS / "keda.yaml", stdout=subprocess.DEVNULL)
    kubectl("-n", "argo-rollouts", "rollout", "status", "deploy/argo-rollouts", "--timeout=180s")
    for d in ("keda-operator", "keda-metrics-apiserver", "keda-admission"):
        kubectl("-n", "keda", "rollout", "status", f"deploy/{d}", "--timeout=180s")
    kubectl("apply", "-k", "deploy/k8s")
    kubectl("-n", "support-desk", "wait", "rollout/desk", "--for=jsonpath={.status.phase}=Healthy", "--timeout=240s")
    print("Desk http://localhost:8045  Grafana http://localhost:8046  Prometheus http://localhost:8047  Traces http://localhost:8048")


def release(version, settings="{}"):
    json.loads(settings)
    image(version)
    patch = [dict(op="replace", path="/spec/template/spec/containers/0/image", value=f"support-desk:{version}"),
             dict(op="replace", path="/spec/template/spec/containers/0/env/5/value", value=settings)]
    kubectl("-n", "support-desk", "patch", "rollout", "desk", "--type=json", "-p", json.dumps(patch))
    print("Watch it: kubectl --kubeconfig tools/kubeconfig -n support-desk get rollout desk -w")


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) > 1 else "up"
    if what == "up":
        up()
    elif what == "down":
        sh(KIND, "delete", "cluster", "--name", "support-desk")
    elif what == "release":
        release(*sys.argv[2:])
