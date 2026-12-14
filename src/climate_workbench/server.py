"""HTTP server for the Historical Climate Anomaly & Drought-Index Workbench."""

from __future__ import annotations

import argparse
import json
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import numpy as np

from .indices import (
    compute_drought_events,
    compute_heatwaves_tx90p,
    compute_pet_thornthwaite,
    compute_spei,
    compute_spi,
    compute_temperature_anomalies,
)
from .ingest import aggregate_daily_to_monthly, load_station_network, qa_qc_daily
from .synthetic import generate_synthetic_network
from .trends import mann_kendall, theil_sen


def _clean_list(arr: np.ndarray) -> list[float | None]:
    return [None if not np.isfinite(v) else round(float(v), 4) for v in arr]


class WorkbenchState:
    """Preloaded station network and cached monthly/QA data."""

    def __init__(self, data_dir: Path) -> None:
        self.data_dir = data_dir
        self.net = load_station_network(data_dir)
        self.tmax, self.tmin, self.prcp, self.qa = qa_qc_daily(
            self.net.dates, self.net.tmax, self.net.tmin, self.net.prcp
        )
        self.monthly = aggregate_daily_to_monthly(
            self.net.dates, self.tmax, self.tmin, self.prcp
        )
        lats = np.array([m["lat"] for m in self.net.metadata], dtype=np.float64)
        self.pet = compute_pet_thornthwaite(
            self.monthly.tmean, self.monthly.years, self.monthly.months, lats
        )
        self.wb = self.monthly.prcp - self.pet
        self.monthly_anom, self.annual_years, self.annual_anom = compute_temperature_anomalies(
            self.monthly.tmean, self.monthly.years, self.monthly.months
        )
        self.id_to_idx = {sid: i for i, sid in enumerate(self.net.station_ids)}

    def list_stations(self) -> list[dict]:
        out = []
        for i, m in enumerate(self.net.metadata):
            mk = mann_kendall(self.annual_anom[i])
            ts = theil_sen(self.annual_anom[i], self.annual_years.astype(np.float64))
            out.append(
                {
                    **m,
                    "slope_c_per_decade": round(ts["slope"] * 10.0, 4),
                    "mk_p_value": round(mk["p_value"], 6),
                    "missing_tmax_days": self.qa["missing_tmax_days"][i],
                    "impossible_tmin_gt_tmax": self.qa["impossible_tmin_gt_tmax"][i],
                    "impossible_prcp_lt_0": self.qa["impossible_prcp_lt_0"][i],
                }
            )
        return out

    def station_detail(self, station_id: str, scale: int = 3) -> dict | None:
        if station_id not in self.id_to_idx:
            return None
        i = self.id_to_idx[station_id]
        spi = compute_spi(self.monthly.prcp[i], scale=scale)
        spei = compute_spei(self.wb[i], scale=scale)
        mk = mann_kendall(self.annual_anom[i])
        ts = theil_sen(self.annual_anom[i], self.annual_years.astype(np.float64))
        droughts = compute_drought_events(spi, self.monthly.years, self.monthly.months, threshold=-1.0)
        heatwaves = compute_heatwaves_tx90p(self.net.dates, self.tmax[i : i + 1])[0]

        labels = [
            f"{int(y):04d}-{int(m):02d}"
            for y, m in zip(self.monthly.years, self.monthly.months)
        ]
        return {
            "metadata": self.net.metadata[i],
            "scale": scale,
            "qa": {
                "missing_tmax_days": self.qa["missing_tmax_days"][i],
                "missing_tmin_days": self.qa["missing_tmin_days"][i],
                "missing_prcp_days": self.qa["missing_prcp_days"][i],
                "longest_gap_tmax": self.qa["longest_gap_tmax"][i],
                "impossible_tmin_gt_tmax": self.qa["impossible_tmin_gt_tmax"][i],
                "impossible_prcp_lt_0": self.qa["impossible_prcp_lt_0"][i],
            },
            "annual_years": self.annual_years.tolist(),
            "annual_anom": _clean_list(self.annual_anom[i]),
            "trend": {
                "slope_c_per_decade": round(ts["slope"] * 10.0, 4),
                "intercept": round(ts["intercept"], 4),
                "mk_S": mk["S"],
                "mk_Z": round(mk["Z"], 4),
                "mk_p_value": round(mk["p_value"], 6),
            },
            "monthly_labels": labels,
            "spi": _clean_list(spi),
            "spei": _clean_list(spei),
            "droughts": sorted(droughts, key=lambda d: d["severity"], reverse=True)[:25],
            "heatwaves": sorted(heatwaves, key=lambda h: h["duration_days"], reverse=True)[:25],
        }


def make_handler(state: WorkbenchState, web_dir: Path):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args) -> None:
            pass

        def _send_json(self, payload: dict | list, status: int = 200) -> None:
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _send_file(self, path: Path, content_type: str) -> None:
            if not path.is_file():
                self.send_error(HTTPStatus.NOT_FOUND)
                return
            data = path.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path
            if path == "/" or path == "/index.html":
                self._send_file(web_dir / "index.html", "text/html; charset=utf-8")
            elif path == "/styles.css":
                self._send_file(web_dir / "styles.css", "text/css; charset=utf-8")
            elif path == "/app.js":
                self._send_file(web_dir / "app.js", "application/javascript; charset=utf-8")
            elif path == "/api/stations":
                self._send_json({"stations": state.list_stations()})
            elif path.startswith("/api/station/"):
                sid = path.split("/api/station/", 1)[1].strip("/")
                qs = parse_qs(parsed.query)
                scale = int(qs.get("scale", ["3"])[0])
                detail = state.station_detail(sid, scale=scale)
                if detail is None:
                    self._send_json({"error": f"Unknown station {sid}"}, status=404)
                else:
                    self._send_json(detail)
            elif path == "/api/benchmark":
                t0 = time.perf_counter()
                syn = generate_synthetic_network(n_stations=100, n_years=30, seed=7)
                tx, tn, pr, _ = qa_qc_daily(syn.dates, syn.tmax, syn.tmin, syn.prcp)
                mon = aggregate_daily_to_monthly(syn.dates, tx, tn, pr)
                from .indices import compute_spi_batch
                _ = compute_spi_batch(mon.prcp, scale=3)
                elapsed = time.perf_counter() - t0
                rows = int(syn.tmax.size)
                self._send_json(
                    {
                        "stations": 100,
                        "years": 30,
                        "daily_rows": rows,
                        "elapsed_sec": round(elapsed, 4),
                        "rows_per_sec": int(rows / max(elapsed, 1e-6)),
                    }
                )
            else:
                self.send_error(HTTPStatus.NOT_FOUND)

    return Handler


def create_server(host: str = "127.0.0.1", port: int = 8060, data_dir: Path | None = None) -> ThreadingHTTPServer:
    root = Path(__file__).resolve().parent.parent.parent
    d_dir = data_dir or (root / "data")
    web_dir = Path(__file__).resolve().parent / "web"
    state = WorkbenchState(d_dir)
    return ThreadingHTTPServer((host, port), make_handler(state, web_dir))


def main() -> None:
    parser = argparse.ArgumentParser(description="Climate & Drought Workbench HTTP Server")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8060)
    parser.add_argument("--data-dir", type=Path, default=None)
    args = parser.parse_args()

    server = create_server(host=args.host, port=args.port, data_dir=args.data_dir)
    print(f"Serving Climate & Drought Workbench at http://{args.host}:{args.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
