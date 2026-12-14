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
    compute_pet_hargreaves,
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
        self.pet_hargreaves = compute_pet_hargreaves(
            self.monthly.tmax, self.monthly.tmin, self.monthly.years, self.monthly.months, lats
        )
        self.wb_hargreaves = self.monthly.prcp - self.pet_hargreaves
        self.monthly_anom, self.annual_years, self.annual_anom = compute_temperature_anomalies(
            self.monthly.tmean, self.monthly.years, self.monthly.months, baseline=(1961, 1990)
        )
        self.monthly_anom_9120, _, self.annual_anom_9120 = compute_temperature_anomalies(
            self.monthly.tmean, self.monthly.years, self.monthly.months, baseline=(1991, 2020)
        )
        self.id_to_idx = {sid: i for i, sid in enumerate(self.net.station_ids)}

        # Compute monthly QA/QC completeness (%)
        n_s, n_m = self.monthly.tmean.shape
        self.monthly_completeness = np.zeros((n_s, n_m), dtype=np.float64)
        date_ym = self.net.dates.astype("datetime64[M]")
        valid_tmax = np.isfinite(self.tmax)
        for m_idx, (y, m) in enumerate(zip(self.monthly.years, self.monthly.months)):
            ym_str = f"{int(y):04d}-{int(m):02d}"
            mask = date_ym == np.datetime64(ym_str, "M")
            total_days = int(np.sum(mask))
            if total_days > 0:
                self.monthly_completeness[:, m_idx] = 100.0 * np.sum(valid_tmax[:, mask], axis=1) / total_days

        world_path = self.data_dir / "world_countries.geojson"
        coast_path = self.data_dir / "world_coastlines.json"
        if world_path.is_file():
            self.world_map = json.loads(world_path.read_text(encoding="utf-8"))
        elif coast_path.is_file():
            self.world_map = json.loads(coast_path.read_text(encoding="utf-8"))
        else:
            self.world_map = {"type": "FeatureCollection", "features": []}
        self.coastlines = self.world_map

    def list_stations(self) -> list[dict]:
        out = []
        for i, m in enumerate(self.net.metadata):
            mk = mann_kendall(self.annual_anom[i])
            ts = theil_sen(self.annual_anom[i], self.annual_years.astype(np.float64))
            spi3 = compute_spi(self.monthly.prcp[i], scale=3)
            spei3 = compute_spei(self.wb[i], scale=3)
            fin_spi = spi3[np.isfinite(spi3)]
            fin_spei = spei3[np.isfinite(spei3)]
            latest_spi = round(float(fin_spi[-1]), 3) if fin_spi.size > 0 else None
            latest_spei = round(float(fin_spei[-1]), 3) if fin_spei.size > 0 else None
            peak_drought = round(float(np.min(fin_spi)), 3) if fin_spi.size > 0 else None
            start_yr = int(str(m.get("start_date", "1900"))[:4])
            end_yr = int(str(m.get("end_date", "2025"))[:4])
            out.append(
                {
                    **m,
                    "slope_c_per_decade": round(ts["slope"] * 10.0, 4),
                    "mk_p_value": round(mk["p_value"], 6),
                    "missing_tmax_days": self.qa["missing_tmax_days"][i],
                    "impossible_tmin_gt_tmax": self.qa["impossible_tmin_gt_tmax"][i],
                    "impossible_prcp_lt_0": self.qa["impossible_prcp_lt_0"][i],
                    "latest_spi": latest_spi,
                    "latest_spei": latest_spei,
                    "peak_drought_severity": peak_drought,
                    "record_years": max(1, end_yr - start_yr + 1),
                }
            )
        return out

    def station_detail(
        self,
        station_id: str,
        scale: int = 3,
        pet: str = "thornthwaite",
        baseline: str = "1961-1990",
    ) -> dict | None:
        if station_id not in self.id_to_idx:
            return None
        i = self.id_to_idx[station_id]
        wb_arr = self.wb_hargreaves[i] if pet == "hargreaves" else self.wb[i]
        ann_anom = self.annual_anom_9120[i] if baseline == "1991-2020" else self.annual_anom[i]
        mon_anom = self.monthly_anom_9120[i] if baseline == "1991-2020" else self.monthly_anom[i]

        spi = compute_spi(self.monthly.prcp[i], scale=scale)
        spei = compute_spei(wb_arr, scale=scale)
        mk = mann_kendall(ann_anom)
        ts = theil_sen(ann_anom, self.annual_years.astype(np.float64))
        droughts = compute_drought_events(spi, self.monthly.years, self.monthly.months, threshold=-1.0)
        heatwaves = compute_heatwaves_tx90p(self.net.dates, self.tmax[i : i + 1])[0]

        # 5-year rolling mean (centered, min 3 valid years)
        n_y = len(ann_anom)
        rolling_5y: list[float | None] = []
        for idx in range(n_y):
            lo = max(0, idx - 2)
            hi = min(n_y, idx + 3)
            win = ann_anom[lo:hi]
            fin = win[np.isfinite(win)]
            rolling_5y.append(round(float(np.mean(fin)), 4) if fin.size >= 3 else None)

        # Annual heatwave days
        hw_days_by_year: dict[int, int] = {int(y): 0 for y in self.annual_years}
        for hw in heatwaves:
            yr = int(str(hw["start_date"])[:4])
            if yr in hw_days_by_year:
                hw_days_by_year[yr] += int(hw["duration_days"])
        annual_heatwave_days = [hw_days_by_year[int(y)] for y in self.annual_years]

        # Year x 12 matrices
        yr_to_row = {int(y): r for r, y in enumerate(self.annual_years)}
        anom_mat = [[None] * 12 for _ in range(n_y)]
        comp_mat = [[None] * 12 for _ in range(n_y)]
        spi_mat = [[None] * 12 for _ in range(n_y)]
        spei_mat = [[None] * 12 for _ in range(n_y)]
        for m_idx, (y, m) in enumerate(zip(self.monthly.years, self.monthly.months)):
            r = yr_to_row.get(int(y))
            c = int(m) - 1
            if r is not None and 0 <= c < 12:
                v_a = mon_anom[m_idx]
                v_c = self.monthly_completeness[i, m_idx]
                v_s = spi[m_idx]
                v_e = spei[m_idx]
                anom_mat[r][c] = round(float(v_a), 3) if np.isfinite(v_a) else None
                comp_mat[r][c] = round(float(v_c), 1) if np.isfinite(v_c) else None
                spi_mat[r][c] = round(float(v_s), 3) if np.isfinite(v_s) else None
                spei_mat[r][c] = round(float(v_e), 3) if np.isfinite(v_e) else None

        labels = [
            f"{int(y):04d}-{int(m):02d}"
            for y, m in zip(self.monthly.years, self.monthly.months)
        ]
        return {
            "metadata": self.net.metadata[i],
            "scale": scale,
            "pet": pet,
            "baseline": baseline,
            "qa": {
                "missing_tmax_days": self.qa["missing_tmax_days"][i],
                "missing_tmin_days": self.qa["missing_tmin_days"][i],
                "missing_prcp_days": self.qa["missing_prcp_days"][i],
                "longest_gap_tmax": self.qa["longest_gap_tmax"][i],
                "impossible_tmin_gt_tmax": self.qa["impossible_tmin_gt_tmax"][i],
                "impossible_prcp_lt_0": self.qa["impossible_prcp_lt_0"][i],
            },
            "annual_years": self.annual_years.tolist(),
            "annual_anom": _clean_list(ann_anom),
            "annual_rolling_5y": rolling_5y,
            "annual_heatwave_days": annual_heatwave_days,
            "trend": {
                "slope_c_per_decade": round(ts["slope"] * 10.0, 4),
                "intercept": round(ts["intercept"], 4),
                "mk_S": mk["S"],
                "mk_Z": round(mk["Z"], 4),
                "mk_p_value": round(mk["p_value"], 6),
            },
            "trend_line": {
                "slope": round(ts["slope"], 6),
                "intercept": round(ts["intercept"], 4),
            },
            "monthly_labels": labels,
            "monthly_dates": labels,
            "monthly_anom_matrix": anom_mat,
            "monthly_completeness_matrix": comp_mat,
            "monthly_spi_matrix": spi_mat,
            "monthly_spei_matrix": spei_mat,
            "spi": _clean_list(spi),
            "spei": _clean_list(spei),
            "droughts": sorted(droughts, key=lambda d: d["severity"], reverse=True)[:25],
            "heatwaves": sorted(heatwaves, key=lambda h: h["duration_days"], reverse=True)[:25],
        }

    def compare_stations(
        self,
        station_a: str,
        station_b: str,
        scale: int = 3,
        pet: str = "thornthwaite",
    ) -> dict | None:
        if station_a not in self.id_to_idx or station_b not in self.id_to_idx:
            return None
        ia = self.id_to_idx[station_a]
        ib = self.id_to_idx[station_b]
        wb_a = self.wb_hargreaves[ia] if pet == "hargreaves" else self.wb[ia]
        wb_b = self.wb_hargreaves[ib] if pet == "hargreaves" else self.wb[ib]

        spi_a = compute_spi(self.monthly.prcp[ia], scale=scale)
        spi_b = compute_spi(self.monthly.prcp[ib], scale=scale)
        spei_a = compute_spei(wb_a, scale=scale)
        spei_b = compute_spei(wb_b, scale=scale)

        anom_a = self.annual_anom[ia]
        anom_b = self.annual_anom[ib]
        valid = np.isfinite(anom_a) & np.isfinite(anom_b)
        if np.sum(valid) >= 3:
            r_val = float(np.corrcoef(anom_a[valid], anom_b[valid])[0, 1])
            pearson_r = round(r_val, 4) if np.isfinite(r_val) else None
        else:
            pearson_r = None

        ts_a = theil_sen(anom_a, self.annual_years.astype(np.float64))
        ts_b = theil_sen(anom_b, self.annual_years.astype(np.float64))
        diff_slope = round((ts_a["slope"] - ts_b["slope"]) * 10.0, 4)

        valid_spi = np.isfinite(spi_a) & np.isfinite(spi_b)
        d_a = (spi_a < -1.0) & valid_spi
        d_b = (spi_b < -1.0) & valid_spi
        either = int(np.sum(d_a | d_b))
        both = int(np.sum(d_a & d_b))
        overlap_pct = round(100.0 * both / either, 2) if either > 0 else 0.0

        labels = [
            f"{int(y):04d}-{int(m):02d}"
            for y, m in zip(self.monthly.years, self.monthly.months)
        ]
        return {
            "station_a": self.net.metadata[ia],
            "station_b": self.net.metadata[ib],
            "scale": scale,
            "pet": pet,
            "annual_years": self.annual_years.tolist(),
            "annual_anom_a": _clean_list(anom_a),
            "annual_anom_b": _clean_list(anom_b),
            "monthly_labels": labels,
            "spi_a": _clean_list(spi_a),
            "spi_b": _clean_list(spi_b),
            "spei_a": _clean_list(spei_a),
            "spei_b": _clean_list(spei_b),
            "pearson_r": pearson_r,
            "diff_warming_slope": diff_slope,
            "drought_overlap_pct": overlap_pct,
        }

    def export_station_csv(self, station_id: str) -> str | None:
        if station_id not in self.id_to_idx:
            return None
        i = self.id_to_idx[station_id]
        spi = compute_spi(self.monthly.prcp[i], scale=3)
        spei = compute_spei(self.wb[i], scale=3)
        lines = ["year_month,tmax_c,tmin_c,prcp_mm,monthly_anom_c,spi_3,spei_3,completeness_pct"]
        for m_idx, (y, m) in enumerate(zip(self.monthly.years, self.monthly.months)):
            ym = f"{int(y):04d}-{int(m):02d}"
            tx = self.monthly.tmax[i, m_idx]
            tn = self.monthly.tmin[i, m_idx]
            pr = self.monthly.prcp[i, m_idx]
            an = self.monthly_anom[i, m_idx]
            sp = spi[m_idx]
            se = spei[m_idx]
            cp = self.monthly_completeness[i, m_idx]
            vals = [
                ym,
                f"{tx:.2f}" if np.isfinite(tx) else "",
                f"{tn:.2f}" if np.isfinite(tn) else "",
                f"{pr:.2f}" if np.isfinite(pr) else "",
                f"{an:.3f}" if np.isfinite(an) else "",
                f"{sp:.3f}" if np.isfinite(sp) else "",
                f"{se:.3f}" if np.isfinite(se) else "",
                f"{cp:.1f}" if np.isfinite(cp) else "",
            ]
            lines.append(",".join(vals))
        return "\n".join(lines) + "\n"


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
            elif path == "/api/world_map":
                self._send_json(state.world_map)
            elif path == "/api/coastlines":
                self._send_json(state.world_map)
            elif path.startswith("/api/station/"):
                sid = path.split("/api/station/", 1)[1].strip("/")
                qs = parse_qs(parsed.query)
                scale = int(qs.get("scale", ["3"])[0])
                pet = qs.get("pet", ["thornthwaite"])[0]
                baseline = qs.get("baseline", ["1961-1990"])[0]
                detail = state.station_detail(sid, scale=scale, pet=pet, baseline=baseline)
                if detail is None:
                    self._send_json({"error": f"Unknown station {sid}"}, status=404)
                else:
                    self._send_json(detail)
            elif path == "/api/compare":
                qs = parse_qs(parsed.query)
                sid_a = qs.get("a", [""])[0]
                sid_b = qs.get("b", [""])[0]
                scale = int(qs.get("scale", ["3"])[0])
                pet = qs.get("pet", ["thornthwaite"])[0]
                comp = state.compare_stations(sid_a, sid_b, scale=scale, pet=pet)
                if comp is None:
                    self._send_json({"error": "Invalid station IDs for comparison"}, status=404)
                else:
                    self._send_json(comp)
            elif path.startswith("/api/export/") and path.endswith(".csv"):
                sid = path[len("/api/export/") : -len(".csv")].strip("/")
                csv_text = state.export_station_csv(sid)
                if csv_text is None:
                    self._send_json({"error": f"Unknown station {sid}"}, status=404)
                else:
                    body = csv_text.encode("utf-8")
                    self.send_response(HTTPStatus.OK)
                    self.send_header("Content-Type", "text/csv; charset=utf-8")
                    self.send_header(
                        "Content-Disposition",
                        f'attachment; filename="{sid}_climate_summary.csv"',
                    )
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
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
