"""Builds dist/support-desk.zip with only what someone needs to run the app.  python make_zip.py"""
import zipfile
from pathlib import Path

HERE = Path(__file__).parent
FILES = ["start.py", "run.py", "app.py", "requirements.txt", "README.md", "PLAN.md", "SKILLS.md", "LICENSES.md", "handoff/shots/2-answer.png", "app/page.html", "app/examples.json", "app/results.json",
         "shop/__init__.py", "shop/policies.json", "shop/facts.json", "shop/saved_replies.json", "shop/orders.json", "evals/__init__.py", "evals/grade.py",
         *[p.relative_to(HERE).as_posix() for p in sorted((HERE / "desk").iterdir()) if p.is_file()]]
out = HERE / "dist/support-desk.zip"
out.parent.mkdir(exist_ok=True)
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
    for f in FILES:
        z.write(HERE / f, f"support-desk/{f}")
print(out, f"{out.stat().st_size / 2**20:.2f} MB")
