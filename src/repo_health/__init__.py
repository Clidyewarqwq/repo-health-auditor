"""repo-health-auditor: score GitHub repositories on maintenance,
documentation, CI and security hygiene."""

from .checks import REGISTRY, run_checks
from .config import Config
from .models import AuditResult, CheckResult, Snapshot
from .scoring import build_result

__version__ = "0.1.0"
__all__ = [
    "REGISTRY",
    "AuditResult",
    "CheckResult",
    "Config",
    "Snapshot",
    "build_result",
    "run_checks",
    "__version__",
]
