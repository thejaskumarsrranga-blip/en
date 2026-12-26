# UCI reference dataset attribution

Georges Hebrail and Alice Berard (2006), Individual Household Electric Power Consumption [Dataset]. UCI Machine Learning Repository. DOI: https://doi.org/10.24432/C58K54. Licensed CC BY 4.0: https://creativecommons.org/licenses/by/4.0/.

Official archive: https://archive.ics.uci.edu/static/public/235/individual+household+electric+power+consumption.zip

The bundled CSV is a derived sample, not original minute-level records. It contains the up to 1,440 contiguous complete one-hour bins (longest run if no 60-day run exists); each is sum of the 60 minute-averaged global active power readings in kW divided by 60, giving kWh. Original French local wall-clock time is preserved, without timezone conversion or interpolation. No artificial spikes are written into this CSV. The CSV digest uses canonical LF line endings for compatibility with Windows Git. See the SHA-256 digests and date range in uci_evaluation.json.

Evaluation adds synthetic high-usage spikes to held-out hours only (70/30 chronological split, seed 42). Historical natural anomalies are unlabeled. Its metrics are valid only for this controlled injection experiment, not verified real-world equipment failures. It is a single French household, not measurements from the VTU campus. The sample is shown in a separate read-only reference dataset panel and never merged into simulated or live device totals.
