# Backtest: local corrections against the big models

Average miss in °F (lower is better). Each fix only uses days before the forecast was issued.

Steamboat uses: gfs_seamless, ecmwf_ifs025, icon_seamless, gem_seamless

## Steamboat, overnight low, all year

| Days ahead | Days tested | Best single model | Average of models | Average bias | Last-30-day fix | Learned fix | Gain over average (95% range) |
|---|---|---|---|---|---|---|---|
| 1 | 709 | 4.1 (ecmwf) | 4.8 | +4.1 | 3.1 | 2.6 | 2.2 (1.9 to 2.6) |
| 3 | 704 | 4.4 (ecmwf) | 4.4 | +3.3 | 3.4 | 3.0 | 1.4 (1.1 to 1.8) |
| 5 | 705 | 5.0 (ecmwf) | 4.6 | +3.0 | 3.8 | 3.6 | 1.0 (0.7 to 1.3) |
| 7 | 705 | 5.7 (ecmwf) | 4.8 | +1.8 | 4.5 | 4.2 | 0.6 (0.3 to 0.9) |

## Steamboat, overnight low, Nov-Mar

| Days ahead | Days tested | Best single model | Average of models | Average bias | Last-30-day fix | Learned fix | Gain over average (95% range) |
|---|---|---|---|---|---|---|---|
| 1 | 294 | 4.4 (gem) | 4.5 | +3.3 | 3.7 | 3.0 | 1.5 (1.1 to 2.0) |
| 3 | 294 | 5.5 (gem) | 4.7 | +2.8 | 4.3 | 3.5 | 1.1 (0.6 to 1.6) |
| 5 | 294 | 5.8 (gem) | 5.0 | +2.5 | 4.7 | 4.4 | 0.6 (0.1 to 1.0) |
| 7 | 294 | 6.7 (gem) | 5.4 | +0.7 | 5.6 | 5.2 | 0.3 (-0.1 to 0.6) |

## Steamboat, daytime high, all year

| Days ahead | Days tested | Best single model | Average of models | Average bias | Last-30-day fix | Learned fix | Gain over average (95% range) |
|---|---|---|---|---|---|---|---|
| 1 | 774 | 2.8 (gfs) | 2.3 | +0.5 | 2.1 | 2.3 | -0.0 (-0.2 to 0.1) |
| 3 | 769 | 3.2 (ecmwf) | 2.8 | -0.5 | 2.6 | 2.6 | 0.1 (0.0 to 0.3) |
| 5 | 770 | 3.8 (ecmwf) | 3.3 | -0.3 | 3.4 | 3.3 | -0.0 (-0.1 to 0.1) |
| 7 | 769 | 5.2 (ecmwf) | 4.4 | -0.6 | 4.3 | 4.3 | 0.1 (-0.0 to 0.3) |

## Steamboat, daytime high, Nov-Mar

| Days ahead | Days tested | Best single model | Average of models | Average bias | Last-30-day fix | Learned fix | Gain over average (95% range) |
|---|---|---|---|---|---|---|---|
| 1 | 314 | 3.3 (icon) | 3.0 | +1.5 | 2.8 | 3.2 | -0.1 (-0.4 to 0.2) |
| 3 | 314 | 3.4 (icon) | 3.4 | -0.2 | 3.3 | 3.4 | 0.1 (-0.2 to 0.3) |
| 5 | 314 | 4.3 (gfs) | 4.0 | -0.2 | 4.0 | 4.0 | -0.1 (-0.3 to 0.2) |
| 7 | 314 | 5.5 (gfs) | 5.0 | -2.0 | 4.7 | 4.7 | 0.3 (0.1 to 0.5) |

Hayden uses: gfs_seamless, ecmwf_ifs025, icon_seamless, gem_seamless

## Hayden, overnight low, all year

| Days ahead | Days tested | Best single model | Average of models | Average bias | Last-30-day fix | Learned fix | Gain over average (95% range) |
|---|---|---|---|---|---|---|---|
| 1 | 676 | 3.4 (gfs) | 2.4 | -1.2 | 2.1 | 2.2 | 0.2 (0.1 to 0.3) |
| 3 | 672 | 3.6 (icon) | 2.8 | -1.4 | 2.6 | 2.6 | 0.3 (0.2 to 0.3) |
| 5 | 673 | 4.2 (icon) | 3.3 | -1.7 | 3.1 | 3.1 | 0.2 (0.1 to 0.3) |
| 7 | 673 | 5.5 (gem) | 4.7 | -2.7 | 4.1 | 4.1 | 0.6 (0.3 to 0.8) |

## Hayden, overnight low, Nov-Mar

| Days ahead | Days tested | Best single model | Average of models | Average bias | Last-30-day fix | Learned fix | Gain over average (95% range) |
|---|---|---|---|---|---|---|---|
| 1 | 325 | 3.9 (gfs) | 2.9 | -1.7 | 2.4 | 2.7 | 0.3 (0.1 to 0.4) |
| 3 | 325 | 4.3 (icon) | 3.3 | -1.9 | 2.9 | 3.0 | 0.2 (0.1 to 0.4) |
| 5 | 325 | 5.0 (icon) | 4.1 | -2.4 | 3.7 | 3.8 | 0.3 (0.1 to 0.5) |
| 7 | 325 | 6.7 (gem) | 5.9 | -4.2 | 5.0 | 4.9 | 1.0 (0.7 to 1.4) |

## Hayden, daytime high, all year

| Days ahead | Days tested | Best single model | Average of models | Average bias | Last-30-day fix | Learned fix | Gain over average (95% range) |
|---|---|---|---|---|---|---|---|
| 1 | 645 | 2.2 (icon) | 2.0 | -0.1 | 2.0 | 2.1 | -0.1 (-0.1 to 0.0) |
| 3 | 640 | 2.8 (icon) | 2.5 | -0.7 | 2.5 | 2.4 | 0.2 (0.1 to 0.2) |
| 5 | 641 | 3.7 (gem) | 3.3 | -0.4 | 3.3 | 3.2 | 0.1 (-0.0 to 0.2) |
| 7 | 640 | 4.8 (gem) | 4.6 | -0.9 | 4.4 | 4.2 | 0.4 (0.1 to 0.6) |

## Hayden, daytime high, Nov-Mar

| Days ahead | Days tested | Best single model | Average of models | Average bias | Last-30-day fix | Learned fix | Gain over average (95% range) |
|---|---|---|---|---|---|---|---|
| 1 | 310 | 2.5 (icon) | 2.5 | +0.1 | 2.4 | 2.6 | -0.0 (-0.2 to 0.1) |
| 3 | 310 | 3.0 (icon) | 3.0 | -1.6 | 2.8 | 2.7 | 0.3 (0.2 to 0.4) |
| 5 | 310 | 4.0 (icon) | 3.6 | -1.6 | 3.4 | 3.4 | 0.2 (0.0 to 0.3) |
| 7 | 310 | 5.1 (gem) | 4.9 | -3.0 | 4.2 | 4.2 | 0.7 (0.4 to 1.0) |
