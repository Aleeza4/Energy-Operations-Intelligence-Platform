"""Editable assumptions for the solar demo dashboard."""

# Assumption placeholders only; these are not official Pakistan tariffs.
TARIFF_PKR_PER_KWH = 50.0
EXPORT_TARIFF_PKR_PER_KWH = 20.0

# Assumption: source AC_POWER is measured in kW; verify before interpreting energy.
AC_POWER_UNIT = "kW"

# Assumption: flag inverters this percentage below the plant median efficiency.
UNDERPERFORMANCE_THRESHOLD = 5.0

# Assumption: irradiation above this value is treated as daylight.
DAYLIGHT_IRRADIATION_MIN = 0.1

# Assumption: a first-week to last-week decline above this value is an
# indicator, not a confirmed diagnosis.
SOILING_FLAG_THRESHOLD = 5.0
SOILING_COMPARISON_WINDOW_DAYS = 7

# Assumption: module temperatures above this value are included in the heat estimate.
HIGH_TEMP_THRESHOLD_C = 65.0

# Assumption: dataset sampling is one 15-minute interval per row.
INTERVAL_HOURS = 0.25

# Assumption: a median raw DC/AC ratio in this range suggests a tenfold scale issue.
DC_AC_SCALE_RATIO_MIN = 8.0
DC_AC_SCALE_RATIO_MAX = 12.0
