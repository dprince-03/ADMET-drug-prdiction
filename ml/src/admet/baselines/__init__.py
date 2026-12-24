"""The control model. Built and evaluated across all 22 endpoints BEFORE any neural code.

If XGBoost on ECFP4 + descriptors cannot roughly reproduce published results for its model class,
the data pipeline is broken and every subsequent number will be wrong in the same way
(CLAUDE.md section 3).
"""
