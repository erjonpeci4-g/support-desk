# The slim Grafana fetches its plugins at every start. Here the two this needs are inside.
FROM grafana/grafana:13.4-slim
RUN for p in prometheus jaeger; do for i in 1 2 3 4 5; do grafana cli plugins install $p && break; sleep 3; done; done; ls /var/lib/grafana/plugins/prometheus /var/lib/grafana/plugins/jaeger > /dev/null
