"""Flask extension instances. Database and rate limiter are added in their milestones."""

from flask_wtf.csrf import CSRFProtect

csrf = CSRFProtect()
