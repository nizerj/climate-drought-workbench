"""Historical Climate Anomaly & Drought-Index Workbench."""

from .ingest import (
    MonthlyDataset,
    StationNetwork,
    aggregate_daily_to_monthly,
    load_station_csv,
    load_station_network,
    qa_qc_daily,
)
from .indices import (
    compute_drought_events,
    compute_heatwaves_tx90p,
    compute_pet_hargreaves,
    compute_pet_thornthwaite,
    compute_spei,
    compute_spei_batch,
    compute_spi,
    compute_spi_batch,
    compute_temperature_anomalies,
)
from .synthetic import generate_synthetic_network
from .trends import mann_kendall, mann_kendall_batch, theil_sen, theil_sen_batch

__all__ = [
    "MonthlyDataset",
    "StationNetwork",
    "aggregate_daily_to_monthly",
    "load_station_csv",
    "load_station_network",
    "qa_qc_daily",
    "compute_drought_events",
    "compute_heatwaves_tx90p",
    "compute_pet_hargreaves",
    "compute_pet_thornthwaite",
    "compute_spei",
    "compute_spei_batch",
    "compute_spi",
    "compute_spi_batch",
    "compute_temperature_anomalies",
    "generate_synthetic_network",
    "mann_kendall",
    "mann_kendall_batch",
    "theil_sen",
    "theil_sen_batch",
]
