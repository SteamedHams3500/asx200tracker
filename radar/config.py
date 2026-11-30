"""Load config.yaml and environment variables into a typed settings object.

Paths are resolved from the directory that contains the chosen config file,
not from the process working directory. Task Scheduler can start in System32
and the database path still lands inside this project.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import yaml
from dotenv import load_dotenv

from radar.errors import ConfigError

FACTOR_NAMES: tuple[str, ...] = ("trend", "quality", "growth", "valuation", "income", "analyst")
CORE_FACTORS: tuple[str, ...] = ("trend", "quality", "growth", "valuation")
REGIME_NAMES: tuple[str, ...] = ("risk_on", "neutral", "risk_off")
TOP_LEVEL_KEYS: frozenset[str] = frozenset(
    {
        "market",
        "universe",
        "database",
        "logging",
        "data",
        "regimes",
        "signals",
        "risk_penalty",
        "commodity_sectors",
        "confidence",
        "disclaimer",
    }
)
SECRET_KEYS: frozenset[str] = frozenset(
    {
        "smtp_password",
        "smtp_user",
        "smtp_host",
        "telegram_bot_token",
        "telegram_chat_id",
        "password",
        "api_key",
    }
)
REQUIRED_DISCLAIMER = (
    "General information only, not financial advice. "
    "Past performance does not guarantee future results. "
    "Consider your own circumstances or speak to a licensed adviser."
)


@dataclass(frozen=True)
class MarketConfig:
    timezone: str
    close_hour: int
    close_minute: int
    close_buffer_minutes: int
    index_ticker: str
    holidays: frozenset[date]


@dataclass(frozen=True)
class UniverseConfig:
    constituents_path: Path
    min_history_years: int
    min_avg_daily_value_aud: float
    avg_value_lookback_days: int


@dataclass(frozen=True)
class LoggingConfig:
    level: str
    directory: Path


@dataclass(frozen=True)
class DataConfig:
    price_ttl_hours: float
    fundamentals_ttl_hours: float
    history_is_final_after_days: int
    fetch_retries: int
    retry_sleep_seconds: float
    debt_to_equity_is_percent: bool
    max_plausible_decimal_yield: float
    ratio_percent_threshold: float
    statement_reporting_lag_days: int


@dataclass(frozen=True)
class WeightSet:
    trend: float
    quality: float
    growth: float
    valuation: float
    income: float
    analyst: float

    def as_dict(self) -> dict[str, float]:
        return {name: float(getattr(self, name)) for name in FACTOR_NAMES}

    @property
    def total(self) -> float:
        return sum(self.as_dict().values())


@dataclass(frozen=True)
class RegimeConfig:
    name: str
    score_threshold: float
    max_alerts: int
    weights: WeightSet


@dataclass(frozen=True)
class SignalsConfig:
    core_factors: tuple[str, ...]
    core_factor_min: float
    core_factors_required: int
    min_upside: float
    cooldown_days: int
    score_improvement_to_realert: float
    thesis_deterioration_score: float
    earnings_blackout_days: int
    entry_zone_atr_multiple: float
    stop_atr_multiple: float
    atr_period: int
    target_months: int


@dataclass(frozen=True)
class RiskPenaltyConfig:
    max_points: float
    high_volatility: float
    large_drawdown: float
    high_leverage: float
    earnings_within_blackout: float
    commodity_dependence: float


@dataclass(frozen=True)
class ScoreBucket:
    name: str
    min_score: float
    max_score: float


@dataclass(frozen=True)
class ConfidenceConfig:
    high_min_hit_rate: float
    medium_min_hit_rate: float
    hit_return_threshold: float
    buckets: tuple[ScoreBucket, ...]


@dataclass(frozen=True)
class SmtpConfig:
    host: str
    port: int
    user: str
    password: str
    sender: str
    recipient: str
    use_tls: bool

    @property
    def enabled(self) -> bool:
        return bool(self.host and self.sender and self.recipient)


@dataclass(frozen=True)
class TelegramConfig:
    bot_token: str
    chat_id: str

    @property
    def enabled(self) -> bool:
        return bool(self.bot_token and self.chat_id)


@dataclass(frozen=True)
class AppConfig:
    config_path: Path
    project_root: Path
    market: MarketConfig
    universe: UniverseConfig
    database_url: str
    logging: LoggingConfig
    data: DataConfig
    regimes: dict[str, RegimeConfig]
    signals: SignalsConfig
    risk_penalty: RiskPenaltyConfig
    commodity_sectors: frozenset[str]
    confidence: ConfidenceConfig
    disclaimer: str
    smtp: SmtpConfig
    telegram: TelegramConfig

    def bucket_for_score(self, score: float) -> str | None:
        """Half-open bucket name for a composite score, or None below the lowest bucket."""
        for bucket in self.confidence.buckets:
            if bucket.min_score <= score < bucket.max_score:
                return bucket.name
        return None

    def last_completed_session(self, now):
        from radar.calendar import last_completed_session

        return last_completed_session(
            now,
            tz_name=self.market.timezone,
            close_hour=self.market.close_hour,
            close_minute=self.market.close_minute,
            close_buffer_minutes=self.market.close_buffer_minutes,
            holidays=self.market.holidays,
        )


def load_config(path: Path | None = None) -> AppConfig:
    """Load settings. Environment variables override the database URL and log level."""
    _load_env_files()
    config_path = _resolve_config_path(path)
    if not config_path.is_file():
        raise ConfigError(f"Config file not found: {config_path}")
    # A second pass picks up .env sitting beside the config when cwd is elsewhere.
    load_dotenv(config_path.parent / ".env", override=False)
    with config_path.open(encoding="utf-8") as handle:
        raw = yaml.safe_load(handle)
    if not isinstance(raw, dict):
        raise ConfigError("config.yaml must be a mapping at the top level")
    return AppConfig(
        config_path=config_path,
        project_root=config_path.parent,
        **_from_mapping(raw, config_path.parent),
    )


def _load_env_files() -> None:
    cwd_env = Path.cwd() / ".env"
    if cwd_env.is_file():
        load_dotenv(cwd_env, override=False)


def _resolve_config_path(path: Path | None) -> Path:
    if path is not None:
        return path.resolve()
    env = os.environ.get("RADAR_CONFIG")
    if env:
        candidate = Path(env)
        if not candidate.is_absolute():
            candidate = Path.cwd() / candidate
        return candidate.resolve()
    cwd_candidate = Path.cwd() / "config.yaml"
    if cwd_candidate.is_file():
        return cwd_candidate.resolve()
    return Path(__file__).resolve().parents[1] / "config.yaml"


def _from_mapping(raw: dict, root: Path) -> dict:
    _reject_secrets(raw)
    unknown = set(raw) - TOP_LEVEL_KEYS
    if unknown:
        raise ConfigError(f"Unknown config.yaml keys: {', '.join(sorted(unknown))}")
    market = _market(_section(raw, "market"))
    universe_raw = _section(raw, "universe")
    constituents = Path(str(_require(universe_raw, "constituents_path")))
    if not constituents.is_absolute():
        constituents = root / constituents
    database = _section(raw, "database")
    logging_raw = _section(raw, "logging")
    log_dir = Path(str(_require(logging_raw, "directory")))
    if not log_dir.is_absolute():
        log_dir = root / log_dir
    disclaimer = str(_require(raw, "disclaimer")).strip()
    if disclaimer != REQUIRED_DISCLAIMER:
        raise ConfigError("disclaimer must match the required general-information wording")
    regimes = {
        name: _regime(name, _section(_section(raw, "regimes"), name))
        for name in REGIME_NAMES
    }
    return {
        "market": market,
        "universe": UniverseConfig(
            constituents_path=constituents,
            min_history_years=_int(universe_raw, "min_history_years", minimum=1),
            min_avg_daily_value_aud=_float(universe_raw, "min_avg_daily_value_aud", minimum=0),
            avg_value_lookback_days=_int(universe_raw, "avg_value_lookback_days", minimum=1),
        ),
        "database_url": _resolve_database_url(str(_require(database, "url")), root),
        "logging": LoggingConfig(
            level=str(os.environ.get("RADAR_LOG_LEVEL", _require(logging_raw, "level"))).upper(),
            directory=log_dir,
        ),
        "data": _data(_section(raw, "data")),
        "regimes": regimes,
        "signals": _signals(_section(raw, "signals")),
        "risk_penalty": _risk(_section(raw, "risk_penalty")),
        "commodity_sectors": frozenset(str(item) for item in _require(raw, "commodity_sectors")),
        "confidence": _confidence(_section(raw, "confidence")),
        "disclaimer": disclaimer,
        "smtp": _smtp_from_env(),
        "telegram": TelegramConfig(
            bot_token=os.environ.get("TELEGRAM_BOT_TOKEN", ""),
            chat_id=os.environ.get("TELEGRAM_CHAT_ID", ""),
        ),
    }


def _market(section: dict) -> MarketConfig:
    holidays: set[date] = set()
    for item in section.get("holidays") or []:
        try:
            holidays.add(date.fromisoformat(str(item)))
        except ValueError as exc:
            raise ConfigError(f"market.holidays entry is not YYYY-MM-DD: {item}") from exc
    return MarketConfig(
        timezone=str(_require(section, "timezone")),
        close_hour=_int(section, "close_hour", minimum=0, maximum=23),
        close_minute=_int(section, "close_minute", minimum=0, maximum=59),
        close_buffer_minutes=_int(section, "close_buffer_minutes", minimum=0, maximum=180),
        index_ticker=str(_require(section, "index_ticker")),
        holidays=frozenset(holidays),
    )


def _data(section: dict) -> DataConfig:
    return DataConfig(
        price_ttl_hours=_float(section, "price_ttl_hours", minimum=0),
        fundamentals_ttl_hours=_float(section, "fundamentals_ttl_hours", minimum=0),
        history_is_final_after_days=_int(section, "history_is_final_after_days", minimum=0),
        fetch_retries=_int(section, "fetch_retries", minimum=1, maximum=6),
        retry_sleep_seconds=_float(section, "retry_sleep_seconds", minimum=0),
        debt_to_equity_is_percent=_bool(section, "debt_to_equity_is_percent"),
        max_plausible_decimal_yield=_float(section, "max_plausible_decimal_yield", minimum=0, maximum=1),
        ratio_percent_threshold=_float(section, "ratio_percent_threshold", minimum=0),
        statement_reporting_lag_days=_int(section, "statement_reporting_lag_days", minimum=0),
    )


def _regime(name: str, section: dict) -> RegimeConfig:
    weights = _weights(name, _section(section, "weights"))
    return RegimeConfig(
        name=name,
        score_threshold=_float(section, "score_threshold", minimum=0, maximum=100),
        max_alerts=_int(section, "max_alerts", minimum=0, maximum=20),
        weights=weights,
    )


def _weights(regime: str, section: dict) -> WeightSet:
    missing = [name for name in FACTOR_NAMES if name not in section]
    extra = [name for name in section if name not in FACTOR_NAMES]
    if missing or extra:
        raise ConfigError(
            f"regimes.{regime}.weights must contain exactly {', '.join(FACTOR_NAMES)}"
        )
    values = {name: _float(section, name, minimum=0, maximum=1) for name in FACTOR_NAMES}
    total = sum(values.values())
    if abs(total - 1.0) > 1e-6:
        raise ConfigError(f"regimes.{regime}.weights sum to {total:.4f}, expected 1.0")
    return WeightSet(**values)


def _signals(section: dict) -> SignalsConfig:
    core = tuple(str(item) for item in _require(section, "core_factors"))
    if core != CORE_FACTORS:
        raise ConfigError(f"signals.core_factors must be {', '.join(CORE_FACTORS)}")
    required = _int(section, "core_factors_required", minimum=1, maximum=len(core))
    return SignalsConfig(
        core_factors=core,
        core_factor_min=_float(section, "core_factor_min", minimum=0, maximum=100),
        core_factors_required=required,
        min_upside=_float(section, "min_upside", minimum=0, maximum=5),
        cooldown_days=_int(section, "cooldown_days", minimum=0),
        score_improvement_to_realert=_float(section, "score_improvement_to_realert", minimum=0),
        thesis_deterioration_score=_float(section, "thesis_deterioration_score", minimum=0, maximum=100),
        earnings_blackout_days=_int(section, "earnings_blackout_days", minimum=0),
        entry_zone_atr_multiple=_float(section, "entry_zone_atr_multiple", minimum=0),
        stop_atr_multiple=_float(section, "stop_atr_multiple", minimum=0),
        atr_period=_int(section, "atr_period", minimum=2),
        target_months=_int(section, "target_months", minimum=1),
    )


def _risk(section: dict) -> RiskPenaltyConfig:
    return RiskPenaltyConfig(
        max_points=_float(section, "max_points", minimum=0, maximum=100),
        high_volatility=_float(section, "high_volatility", minimum=0),
        large_drawdown=_float(section, "large_drawdown", minimum=0),
        high_leverage=_float(section, "high_leverage", minimum=0),
        earnings_within_blackout=_float(section, "earnings_within_blackout", minimum=0),
        commodity_dependence=_float(section, "commodity_dependence", minimum=0),
    )


def _confidence(section: dict) -> ConfidenceConfig:
    high = _float(section, "high_min_hit_rate", minimum=0, maximum=1)
    medium = _float(section, "medium_min_hit_rate", minimum=0, maximum=1)
    if medium > high:
        raise ConfigError("confidence.medium_min_hit_rate cannot exceed high_min_hit_rate")
    buckets_raw = _require(section, "buckets")
    if not isinstance(buckets_raw, list) or not buckets_raw:
        raise ConfigError("confidence.buckets must be a non-empty list")
    buckets: list[ScoreBucket] = []
    previous_max: float | None = None
    for item in buckets_raw:
        if not isinstance(item, dict):
            raise ConfigError("each confidence bucket must be a mapping")
        bucket = ScoreBucket(
            name=str(_require(item, "name")),
            min_score=_float(item, "min", minimum=0, maximum=100),
            max_score=_float(item, "max", minimum=0, maximum=101),
        )
        if bucket.max_score <= bucket.min_score:
            raise ConfigError(f"bucket {bucket.name} max must be greater than min")
        if previous_max is not None and bucket.min_score != previous_max:
            raise ConfigError("confidence buckets must meet exactly, with no gap or overlap")
        previous_max = bucket.max_score
        buckets.append(bucket)
    return ConfidenceConfig(
        high_min_hit_rate=high,
        medium_min_hit_rate=medium,
        hit_return_threshold=_float(section, "hit_return_threshold", minimum=0, maximum=5),
        buckets=tuple(buckets),
    )


def _smtp_from_env() -> SmtpConfig:
    use_tls = os.environ.get("SMTP_USE_TLS", "true").strip().lower() in {"1", "true", "yes"}
    port_text = os.environ.get("SMTP_PORT", "587")
    try:
        port = int(port_text)
    except ValueError as exc:
        raise ConfigError(f"SMTP_PORT is not an integer: {port_text}") from exc
    return SmtpConfig(
        host=os.environ.get("SMTP_HOST", "").strip(),
        port=port,
        user=os.environ.get("SMTP_USER", "").strip(),
        password=os.environ.get("SMTP_PASSWORD", ""),
        sender=os.environ.get("SMTP_FROM", "").strip(),
        recipient=os.environ.get("SMTP_TO", "").strip(),
        use_tls=use_tls,
    )


def _resolve_database_url(url: str, root: Path) -> str:
    override = os.environ.get("RADAR_DB_URL")
    if override:
        url = override
    prefix = "sqlite:///"
    if not url.startswith(prefix):
        return url
    location = url[len(prefix):]
    if location == ":memory:" or location.startswith("file:"):
        return url
    path = Path(location)
    if not path.is_absolute():
        path = (root / path).resolve()
    return prefix + path.as_posix()


def _reject_secrets(raw: dict) -> None:
    found: list[str] = []

    def walk(node: object, trail: str) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                if str(key).lower() in SECRET_KEYS:
                    found.append(f"{trail}.{key}" if trail else str(key))
                walk(value, f"{trail}.{key}" if trail else str(key))

    walk(raw, "")
    if found:
        raise ConfigError(
            "Secrets belong in .env, not config.yaml: " + ", ".join(found)
        )


def _section(data: dict, key: str) -> dict:
    value = data.get(key)
    if not isinstance(value, dict):
        raise ConfigError(f"config.yaml is missing the '{key}' section")
    return value


def _require(data: dict, key: str) -> object:
    if key not in data:
        raise ConfigError(f"config.yaml is missing '{key}'")
    return data[key]


def _float(data: dict, key: str, *, minimum: float | None = None, maximum: float | None = None) -> float:
    value = _require(data, key)
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ConfigError(f"'{key}' must be a number") from exc
    _check_bounds(key, number, minimum, maximum)
    return number


def _int(data: dict, key: str, *, minimum: int | None = None, maximum: int | None = None) -> int:
    value = _require(data, key)
    if isinstance(value, bool) or not isinstance(value, int):
        raise ConfigError(f"'{key}' must be an integer")
    _check_bounds(key, value, minimum, maximum)
    return value


def _bool(data: dict, key: str) -> bool:
    value = _require(data, key)
    if not isinstance(value, bool):
        raise ConfigError(f"'{key}' must be true or false")
    return value


def _check_bounds(key: str, number: float, minimum: float | None, maximum: float | None) -> None:
    if minimum is not None and number < minimum:
        raise ConfigError(f"'{key}' must be >= {minimum}")
    if maximum is not None and number > maximum:
        raise ConfigError(f"'{key}' must be <= {maximum}")
