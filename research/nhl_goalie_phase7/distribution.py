"""Read a frozen fixture bank at the NHL context model's count-likelihood boundary."""

from dataclasses import dataclass
import math

from scripts.c03_context_cohorts import CohortError
from v2.contracts import ContractError, EventProbabilities, finite, require_id

from .conformance import PACKET_FIELDS, _load_fixture, _require, _validate_exposure

SCHEMA = "v25_nhl_goalie_predictive_scenario_bank_v1"
MODEL_VERSION = "nhl-context-challenger-v1"
MAX_SCENARIOS = 4000
COMPONENT_FIELDS = {"game_seconds", "goalie_seconds", "shots_per_minute",
                    "volume_dispersion", "conditional_save_probability"}


@dataclass(frozen=True)
class GoalieIdentity:
    event_id: str
    team_id: str
    opponent_id: str
    player_id: str


@dataclass(frozen=True)
class _Scenario:
    goalie_seconds: float
    mean_shots: float
    dispersion: float
    save_probability: float
    shots_nb_probability: float
    saves_nb_probability: float


def _nb_probability(mean, dispersion):
    probability = dispersion / (dispersion + mean)
    _require(0 < probability < 1 or mean == 0, "GOALIE_BANK_NUMERIC_RANGE")
    return probability


def _read_scenario(item):
    _require(isinstance(item, dict) and set(item) == COMPONENT_FIELDS,
             "GOALIE_BANK_COMPONENT_FIELDS_INVALID")
    goalie_seconds = finite(item["goalie_seconds"], "goalie_seconds")
    _validate_exposure(finite(item["game_seconds"], "game_seconds"), goalie_seconds)
    rate = finite(item["shots_per_minute"], "shots_per_minute")
    dispersion = finite(item["volume_dispersion"], "volume_dispersion")
    probability = finite(item["conditional_save_probability"], "conditional_save_probability")
    _require(rate > 0 and dispersion > 0 and 0 <= probability <= 1, "GOALIE_BANK_PARAMETER_INVALID")
    mean = goalie_seconds / 60 * rate
    _require(math.isfinite(mean) and mean > 0, "GOALIE_BANK_NUMERIC_RANGE")
    return _Scenario(goalie_seconds, mean, dispersion, probability,
                     _nb_probability(mean, dispersion),
                     _nb_probability(mean * probability, dispersion))


@dataclass(frozen=True)
class GoalieDistribution:
    """Equal-weight mixture of the context engine's paired posterior draws.

    Shots faced follow NB. Given shots faced and the draw's already-sampled beta
    save probability, saves follow Binomial. Marginal saves are NB by thinning.
    """
    _scenarios: tuple[_Scenario, ...]

    @property
    def expected_goalie_seconds(self):
        return math.fsum(s.goalie_seconds / len(self._scenarios) for s in self._scenarios)

    @property
    def expected_shots_faced(self):
        return math.fsum(s.mean_shots / len(self._scenarios) for s in self._scenarios)

    @property
    def expected_saves(self):
        return math.fsum(s.mean_shots * s.save_probability / len(self._scenarios) for s in self._scenarios)

    def joint_mass(self, shots_faced: int, saves: int) -> float:
        """P(shots faced and saves), conditional on starting."""
        from scipy.stats import binom, nbinom

        _require(type(shots_faced) is int and type(saves) is int
                 and shots_faced >= 0 and saves >= 0, "GOALIE_COUNT_INVALID")
        if saves > shots_faced:
            return 0.0
        shot_mass = nbinom.pmf(shots_faced, [s.dispersion for s in self._scenarios],
                               [s.shots_nb_probability for s in self._scenarios])
        save_mass = binom.pmf(saves, shots_faced, [s.save_probability for s in self._scenarios])
        return float((shot_mass * save_mass).mean())

    def probabilities(self, stat: str, line: float) -> EventProbabilities:
        """Analytical thresholds for shots faced or saves on the unbounded count law."""
        from scipy.stats import nbinom

        line = finite(line, "line")
        _require(line >= 0, "GOALIE_LINE_INVALID")
        parameters = self._marginal_parameters(stat)
        # Use the survival function directly to preserve small upper-tail probabilities.
        over = nbinom.sf(float(math.floor(line)), *parameters).mean()
        under = nbinom.cdf(float(math.ceil(line) - 1), *parameters).mean()
        push = nbinom.pmf(line, *parameters).mean() if line.is_integer() else 0.0
        return EventProbabilities(float(over), float(under), float(push))

    def _marginal_parameters(self, stat):
        if stat == "shots_faced":
            probabilities = [s.shots_nb_probability for s in self._scenarios]
        elif stat == "saves":
            probabilities = [s.saves_nb_probability for s in self._scenarios]
        else:
            raise ContractError("GOALIE_STAT_UNSUPPORTED")
        return [s.dispersion for s in self._scenarios], probabilities


@dataclass(frozen=True)
class GoalieBankResult:
    status: str
    reason: str | None = None
    distribution: GoalieDistribution | None = None
    identity: GoalieIdentity | None = None
    input_sha256: str | None = None
    conditioning: str | None = None
    start_probability: None = None
    research_only: bool = True


def load_goalie_distribution(body: bytes, *, expected_sha256: str,
                             expected_identity: GoalieIdentity, source_root) -> GoalieBankResult:
    """Admit synthetic banks only, using the externally pinned digest and identity."""
    try:
        packet = _load_fixture(body, expected_sha256, SCHEMA,
                               PACKET_FIELDS | {"model_version", "opponent_id"}, source_root)
        _require(packet["model_version"] == MODEL_VERSION, "GOALIE_BANK_MODEL_UNSUPPORTED")
        require_id(packet["opponent_id"], "opponent_id")
        identity = GoalieIdentity(packet["event_id"], packet["team_id"], packet["opponent_id"],
                                  packet["player_id"])
        _require(identity == expected_identity and identity.team_id != identity.opponent_id,
                 "GOALIE_BANK_IDENTITY_MISMATCH")
        scenarios = packet["scenarios"]
        _require(isinstance(scenarios, list) and 1 <= len(scenarios) <= MAX_SCENARIOS,
                 "GOALIE_BANK_SIZE_INVALID")
        components = tuple(_read_scenario(item) for item in scenarios)
        from scipy import stats  # noqa: F401 - require the context model's numerical backend
    except (ContractError, CohortError) as exc:
        return GoalieBankResult("ABSTAIN", str(exc))
    except ImportError:
        return GoalieBankResult("ABSTAIN", "GOALIE_NUMERICAL_BACKEND_UNAVAILABLE")
    except (TypeError, ValueError, OSError, OverflowError):
        return GoalieBankResult("ABSTAIN", "GOALIE_FIXTURE_INPUT_UNREADABLE")
    return GoalieBankResult("FIXTURE_DISTRIBUTION_READY", distribution=GoalieDistribution(components),
                            identity=identity, input_sha256=expected_sha256,
                            conditioning=packet["conditioning"])
