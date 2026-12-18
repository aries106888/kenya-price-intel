# System Limitations and Honest Disclosures

1. **No Price Guarantees**: All forecasts and market recommendations are statistical estimates derived from historical price and weather patterns. Real-world food prices can shift suddenly due to policy changes, transport disruptions, imports, or weather shocks.
2. **Near-Real-Time Means Scheduled Polling**: Upstream sources (KAMIS, NASA POWER, WFP/World Bank) update daily, weekly, or monthly. The scheduler polls every 6 hours (KAMIS), daily (NASA POWER), and weekly (WFP/World Bank), not tick-by-tick streaming.
3. **County Coverage Gaps**: Some counties have fewer markets or longer gaps between KAMIS reports. Counties with fewer than 20 weeks of history are flagged in the weekly improvement report (`reports/improvement_YYYY_WW.md`) and dashboard.
4. **Weather Coverage**: NASA POWER weather is currently fetched for 15 major market counties defined in `config/counties.yaml`. Additional counties can be added via config.
5. **Short-Horizon Autocorrelation**: On 1-week horizons, simple last-value persistence can show lower MAE than gradient-boosted trees because market prices are highly autocorrelated week to week. LightGBM consistently outperforms the 52-week seasonal-naive baseline across all 24 commodity-horizon pairs.
6. **External Messaging Providers**: SMS/USSD/WhatsApp currently run in safe simulator mode (`MESSAGING_PROVIDER=simulator`). Live sending requires operator API keys, webhook secrets, provider contracts, and ODPC compliance review.
7. **Security Realism**: No software system is "unhackable." Defense-in-depth reduces risk through prevention, detection, containment, and recovery, but production deployment requires an independent penetration test, proper secret manager, WAF/DDoS protection, and legal review.
