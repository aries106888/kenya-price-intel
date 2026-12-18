# Weekly Model & Data Improvement Report (2026-W51)
Generated: 2026-12-18T19:43:47.314505+00:00

## 1. Worst Performing Segments (CV)
- `potatoes` h=8w: MAPE=22.84%, MAE=15.898 KES/kg (seasonal MAE=20.406)
- `potatoes` h=6w: MAPE=22.1%, MAE=15.303 KES/kg (seasonal MAE=19.052)
- `potatoes` h=7w: MAPE=21.91%, MAE=15.5 KES/kg (seasonal MAE=19.524)
- `potatoes` h=5w: MAPE=21.08%, MAE=14.802 KES/kg (seasonal MAE=18.344)
- `potatoes` h=4w: MAPE=19.84%, MAE=14.133 KES/kg (seasonal MAE=17.538)

## 2. Feature Importance (Maize 4w Point Model)
- `roll_mean_4`: gain=1002705.7
- `roll_mean_12`: gain=815785.0
- `week_of_year`: gain=178815.7
- `market_code`: gain=177750.9
- `roll_std_12`: gain=165587.2
- `lag_8`: gain=156294.9
- `roll_std_4`: gain=105703.2
- `lag_1`: gain=102105.8

## 3. Priority Data Gaps (Sparse Counties)
- Elgeyo Marakwet: 3 markets, 3 weeks, gap_rate=0.0%
- Kiambu: 2 markets, 4 weeks, gap_rate=0.0%
- Machakos: 2 markets, 7 weeks, gap_rate=0.0%
- Tana River: 1 markets, 10 weeks, gap_rate=0.0%
- Garissa: 1 markets, 19 weeks, gap_rate=0.0%
- Turkana: 3 markets, 22 weeks, gap_rate=20.5%
- Mandera: 1 markets, 29 weeks, gap_rate=51.7%
- Mombasa: 3 markets, 40 weeks, gap_rate=47.4%

## 4. Comparison with Last 4 Reports
- Baseline report (no prior weekly improvement reports yet).

## 5. Ranked Next Experiments
1. Add county-level fuel/transport proxy (EPRA monthly diesel if robots.txt allows).
2. Test county-hierarchical pooling for sparse counties (<20 weeks of KAMIS history).
3. Tune LightGBM `min_child_samples` and seasonal lag interactions for potatoes.
