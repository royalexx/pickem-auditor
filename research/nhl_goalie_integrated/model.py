"""Outcome-free start-category and conditional goalie-count composition."""
from dataclasses import dataclass
import math

from scipy.special import logsumexp
from scipy.stats import binom, nbinom

from research.nhl_sequential.scoring import score as score_count

OTHER = "other"


@dataclass(frozen=True)
class CountArm:
    shape: float
    shot_p: float
    save_p: float

    def __post_init__(self):
        if not all(map(math.isfinite, (self.shape, self.shot_p, self.save_p))):
            raise ValueError("Nonfinite goalie count arm")
        if not (self.shape > 0 and 0 < self.shot_p < 1 and 0 < self.save_p < 1):
            raise ValueError("Invalid goalie count arm")

    def joint_logmass(self, shots, saves):
        if type(shots) is not int or type(saves) is not int or min(shots, saves) < 0:
            raise ValueError("Expected nonnegative integer goalie counts")
        if saves > shots:
            return -math.inf
        return float(nbinom.logpmf(shots, self.shape, self.shot_p)
                     + binom.logpmf(saves, shots, self.save_p))

    def tail(self, stat, minimum):
        if type(minimum) is not int or minimum < 0:
            raise ValueError("Expected nonnegative integer threshold")
        if stat not in ("shots", "saves"):
            raise ValueError("Unknown goalie stat")
        return float(nbinom.sf(minimum-1, self.shape, self.success_p(stat)))

    def success_p(self, stat):
        if stat == "shots":
            return self.shot_p
        if stat == "saves":
            return self.shot_p / (self.shot_p+(1-self.shot_p)*self.save_p)
        raise ValueError("Unknown goalie stat")


def read_arm(raw):
    shots, saves, conversion = raw["shots"], raw["saves"], raw["conditional_save_probability"]
    if shots["family"] != "negative_binomial" or saves["family"] != "negative_binomial":
        raise ValueError("Unsupported goalie count arm")
    arm = CountArm(shots["shape"], shots["p"], conversion)
    if saves["shape"] != arm.shape or not math.isclose(
            saves["p"], arm.shot_p/(arm.shot_p+(1-arm.shot_p)*arm.save_p), rel_tol=1e-12):
        raise ValueError("Saved count marginal disagrees with coherent joint law")
    return arm


class IntegratedStart:
    """A partial joint law. Count-unavailable mass stays in its start category."""

    def __init__(self, start_probabilities, conditional_arms):
        if OTHER not in start_probabilities or not start_probabilities:
            raise ValueError("Missing explicit other start category")
        if any(not isinstance(k, str) or not k for k in start_probabilities):
            raise ValueError("Invalid goalie category")
        if (any(not math.isfinite(p) or not 0 < p <= 1 for p in start_probabilities.values())
                or not math.isclose(math.fsum(start_probabilities.values()), 1., rel_tol=0, abs_tol=1e-12)):
            raise ValueError("Invalid team starter probability simplex")
        if not set(conditional_arms) <= set(start_probabilities)-{OTHER}:
            raise ValueError("Count arm outside named start categories")
        self.starts = dict(start_probabilities)
        self.arms = {k: tuple(v) for k,v in conditional_arms.items()}
        if any(len(v) != 2 or not all(isinstance(arm, CountArm) for arm in v) for v in self.arms.values()):
            raise ValueError("Expected frozen history and matchup arms")

    def partition(self):
        return {"named_with_counts": math.fsum(self.starts[k] for k in self.arms),
                "named_without_counts": math.fsum(p for k,p in self.starts.items() if k != OTHER and k not in self.arms),
                "other": self.starts[OTHER]}

    def nonstart_probability(self, goalie):
        if goalie == OTHER or goalie not in self.starts:
            raise ValueError("Individual non-start probability requires a named goalie")
        return 1-self.starts[goalie]

    @staticmethod
    def components(arms, model):
        if model == "history":
            return arms[:1]
        if model == "joint_50_50":
            return arms
        raise ValueError("Unknown frozen conditional model")

    def conditional_tail(self, goalie, stat, minimum, model):
        if goalie not in self.arms:
            return None
        components = self.components(self.arms[goalie], model)
        return math.fsum(arm.tail(stat, minimum) for arm in components)/len(components)

    def start_and_tail(self, goalie, stat, minimum, model):
        tail = self.conditional_tail(goalie, stat, minimum, model)
        return None if tail is None else self.starts[goalie]*tail

    def conditional_diagnostics(self, goalie, counts, model):
        if goalie not in self.arms or counts is None:
            return None
        components = self.components(self.arms[goalie], model)
        result = {}
        for stat, actual, threshold in zip(("shots", "saves"), counts, (30,25)):
            law = {"family": "mixture", "weights": [1/len(components)]*len(components),
                   "components": [{"family": "negative_binomial", "shape": arm.shape,
                                   "p": arm.success_p(stat)} for arm in components]}
            crps, loss, zero, tail = score_count(law, actual, threshold)
            result[stat] = {"crps": crps, "log_loss": loss, "zero": zero, "upper": tail, "threshold": threshold}
        return result

    def score(self, starter, counts, model):
        if starter is None:
            return {"status": "START_OUTCOME_UNKNOWN"}
        category = starter if starter in self.starts else OTHER
        result = {"category": category, "start_log_loss": -math.log(self.starts[category])}
        if category == OTHER or category not in self.arms or counts is None:
            status = ("OTHER_STARTER" if category == OTHER else "CONDITIONAL_ARM_UNAVAILABLE"
                      if category not in self.arms else "COUNT_OUTCOME_UNKNOWN")
            return dict(result, status=status)
        arms = self.components(self.arms[category], model)
        log_cond = float(logsumexp([arm.joint_logmass(*counts) for arm in arms]))-math.log(len(arms))
        return dict(result, status="SCORED", conditional_log_loss=-log_cond,
                    joint_log_loss=result["start_log_loss"]-log_cond)


def forecast_packet(packet, model):
    """Public forecast-only boundary for one already-admitted fixture team."""
    if set(packet) != {"game", "team", "start_probabilities", "conditional_rows"}:
        raise ValueError("Expected forecast-only team packet")
    arms = {}
    for row in packet["conditional_rows"]:
        if set(row) != {"gid", "team", "player", "models", "conditioning", "confidence"}:
            raise ValueError("Expected frozen conditional forecast fields")
        if (row["gid"],row["team"],row["conditioning"]) != (packet["game"],packet["team"],"starter"):
            raise ValueError("Conditional law does not match fixture team and starter scope")
        if row["player"] in arms:
            raise ValueError("Duplicate conditional goalie")
        arms[row["player"]] = [read_arm(arm) for arm in row["models"]]
    law = IntegratedStart(packet["start_probabilities"], arms)
    selected = {goalie: [vars(arm) for arm in law.components(pair, model)] for goalie,pair in law.arms.items()}
    return {"game": packet["game"], "team": packet["team"], "count_model": model,
            "category_probabilities": law.starts, "partition": law.partition(), "confidence": None,
            "named": {goalie: {"nonstart": law.nonstart_probability(goalie),
                              "count_status": "AVAILABLE" if goalie in selected else "UNAVAILABLE",
                              "count_components_equal_weight": selected.get(goalie),
                              "start_and_shots_30_plus": law.start_and_tail(goalie,"shots",30,model),
                              "start_and_saves_25_plus": law.start_and_tail(goalie,"saves",25,model)}
                      for goalie in law.starts if goalie != OTHER}}
