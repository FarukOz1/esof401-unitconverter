# Unit Converter API

A small Flask API that converts length, mass and time. This is my ESOF401 project. It runs with Docker Compose, GitHub Actions runs the tests and builds the image, and Grafana shows the metrics collected by Prometheus.

## Run it

You need Docker with Compose. Copy the sample file and put your name in `.env` so it shows up in the demo.

```sh
cp .env.example .env
docker compose up --build -d
docker compose ps
```

## Try the API

| Address | What it shows |
| --- | --- |
| `/units` | Units you can use |
| `/convert?value=2.5&from=km&to=m` | 2.5 km converted to 2500 m |
| `/health` | App status and demo name |
| `/metrics` | Metrics read by Prometheus |

```sh
curl http://localhost:8000/health
curl 'http://localhost:8000/convert?value=2.5&from=km&to=m'
```

The two units must be in the same group. For example, converting kilometers to kilograms returns HTTP 400.

## See the requests in Grafana

Open [Prometheus Targets](http://localhost:9090/targets) and check that `unit-converter` is UP. Then open the [Unit Converter dashboard](http://localhost:3000/d/unit-converter/unit-converter). Wait for the first scrape if the Student field is empty.

Run this loop while the dashboard is open. It sends a mix of valid requests and HTTP 400 responses for about 30 seconds.

```sh
for step in $(seq 1 30); do
  curl -fsS -o /dev/null 'http://localhost:8000/convert?value=2.5&from=km&to=m' || break
  if [ "$((step % 3))" -eq 0 ]; then
    curl -sS -o /dev/null -w 'Invalid conversion: HTTP %{http_code}\n' \
      'http://localhost:8000/convert?value=2.5&from=km&to=kg'
  fi
  sleep 1
done
```

The dashboard shows total requests, failed requests, requests per second by HTTP status and the 95th percentile response time. Use `docker compose logs app` to see the same requests in the app logs.

## Run the tests

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
```

On a push or pull request, GitHub Actions installs the dependencies, checks the Python code, runs the tests and builds the Docker image. It starts the three containers and checks that valid and invalid requests show up in Grafana. To run the same check locally, start the stack and run `python3 tests/check_stack.py`.

## Stop it

```sh
docker compose down
```
