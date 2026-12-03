"""Opt-in NHL SOG 80/20 sidecar for the existing deadline shadow runner."""
from collections import Counter
from hashlib import sha256
import math
from pathlib import Path
from statistics import mean

import numpy as np
from scipy.stats import nbinom

from scripts.deepnote_diagnostic_report import EvidenceError
from scripts.v25_deadline_hosted import get_valid, name
from v2 import freeze_pipeline as core

SOG = "shots on goal"
SPEC = {"model": "nhl_sog_empirical_gamma_poisson_80_20_v1", "reference": core.MODEL,
        "selection_commit": "41e69f8489309edc28b452d1b31c6c39b141717a",
        "weights": [.8,.2], "prior_shape":.5,"prior_rate":.5,"historical_min":5,"historical_max":8,
        "conditioning":"played_with_explicit_stat"}


def forecast_schema():
    return {**SPEC, "adapter_sha256":sha256(Path(__file__).read_bytes()).hexdigest()}


def key_for(event, row):
    return event, row["player"], row["team"], row["stat"]


def freeze(seal, observed, models):
    plan = seal["plan"]
    if (plan["sport"] != "NHL" or seal["deadline_missed"] is not False or seal["shadow_only"] is not True
            or core.digest(plan) != seal["plan_sha256"]
            or not core.instant(plan["seal_at"]) <= core.instant(seal["sealed_at"])
            <= observed < core.instant(plan["deadline"])):
        raise ValueError("NHL shadow forecast cannot be frozen at this origin")
    schema = forecast_schema()
    config = core.digest(schema)
    coverage = Counter()
    pairs = []
    seen = set()
    for event in plan["events"]:
        stage = seal["events"][event["id"]]
        packet = stage["result"]
        if packet["rows"]:
            ref = packet["model_sha256"]
            model = models[ref]
            if (model["model"] != core.MODEL or core.digest(model) != ref
                    or stage["plan_sha256"] != seal["plan_sha256"]
                    or not core.instant(plan["opens_at"]) <= core.instant(stage["at"])
                    < min(core.instant(plan["stop_at"]), core.instant(event["start"]))):
                raise ValueError("Empirical model or stage does not match the frozen origin")
            # Reapply the hosted bounds for preparation, history clocks, team and target-event exclusion.
            if core.forecast(event, plan, model) != packet["rows"]:
                raise ValueError("Empirical rows differ from the origin-bounded forecast")
        for row in packet["rows"]:
            ident = key_for(event["id"],row)
            if ident in seen:
                raise ValueError("Duplicate empirical identity")
            seen.add(ident)
            if row["stat"] != SOG or row["status"] != "FORECAST":
                coverage["unavailable_empirical_or_stat"] += 1
                continue
            n = row["sample_size"]
            if n < SPEC["historical_min"]:
                coverage["below_80_20_minimum"] += 1
                continue
            hist = row["histogram"]
            if (type(n) is not int or n > SPEC["historical_max"]
                    or row["conditioning"] != SPEC["conditioning"] or row["participation_probability"] is not None
                    or any(type(k) is not int or type(m) is not int or not 0 <= k <= 100 or m <= 0 for k,m in hist)
                    or sorted(set(k for k,_ in hist)) != [k for k,_ in hist]
                    or n != sum(m for _,m in hist)):
                raise ValueError("Invalid frozen NHL SOG histogram")
            shape = SPEC["prior_shape"]+sum(k*m for k,m in hist)
            rate = SPEC["prior_rate"]+n
            primary = {"family":"empirical", "histogram":hist, "sample_size":n}
            tail = {"family":"negative_binomial", "shape":shape, "p":rate/(rate+1)}
            pairs.append({"identity":list(ident), "candidate_id":core.digest([seal["plan_sha256"],*ident]),
                          "empirical_input_sha256":core.digest(row), "empirical_model_sha256":packet["model_sha256"],
                          "reference":primary, "challenger":{"family":"mixture","weights":SPEC["weights"],
                                                            "components":[primary,tail]},
                          "confidence":None, "confidence_status":"NO_AUTHENTIC_AS_OF_CONTRACT"})
            coverage["forecast_pairs"] += 1
    return {"schema":"nhl-sog-daily-sidecar-v1","model":schema,"model_sha256":config,
            "frozen_at":core.stamp(observed),"empirical_seal_sha256":core.digest(seal),
            "coverage":dict(coverage),"pairs":pairs}


def count_scores(pair, actual):
    if type(actual) is not int or not 0 <= actual <= 255:
        raise ValueError("Invalid explicit played SOG outcome")
    control, tail = pair["challenger"]["components"]
    points = np.arange(256)
    empirical = sum(freq*(points < count) for count,freq in control["histogram"])/control["sample_size"]
    shape,p = tail["shape"],tail["p"]
    survival = nbinom.sf(points,shape,p)
    empirical_mass = dict(control["histogram"]).get(actual,0)/control["sample_size"]
    ew,tw = pair["challenger"]["weights"]
    bound = tw**2 * survival[-1] * shape*(1-p)/p * nbinom.sf(254,shape+1,p)
    if bound > 1e-9:
        raise ValueError("SOG CRPS remainder too large")
    log_control = math.log(empirical_mass) if empirical_mass else -math.inf
    log_challenger = float(np.logaddexp(math.log(ew)+log_control, math.log(tw)+nbinom.logpmf(actual,shape,p)))
    result = []
    for distribution,log_mass in ((empirical,log_control),(ew*empirical+tw*survival,log_challenger)):
        result.append({"crps":float(np.sum((distribution-(points<actual))**2)),
                       "log_loss":-log_mass if math.isfinite(log_mass) else None,
                       "infinite_log_loss":not math.isfinite(log_mass),
                       "zero":1-float(distribution[0]),"five_plus":float(distribution[4])})
    return result


def compare(sidecar, grade):
    if grade["status"] != "GRADED" or grade["seal_sha256"] != sidecar["empirical_seal_sha256"]:
        raise ValueError("Official morning grade does not bind the frozen empirical seal")
    scored = {}
    for event,item in grade["events"].items():
        if item["status"] != "FINAL":
            continue
        for row in item["rows"]:
            ident = key_for(event,row)
            if ident in scored:
                raise ValueError("Duplicate official grade identity")
            scored[ident] = row
    coverage = Counter(sidecar["coverage"])
    rows = []
    for pair in sidecar["pairs"]:
        actual = scored.get(tuple(pair["identity"]))
        if actual is None or actual["status"] != "SCORED":
            coverage["no_explicit_played_grade"] += 1
            continue
        original, challenger = count_scores(pair,actual["actual"])
        if (not math.isclose(original["crps"],actual["crps"],abs_tol=1e-12)
                or original["infinite_log_loss"] != actual["infinite_log_loss"]):
            raise ValueError("Empirical score disagrees with official-grade contract")
        rows.append({"candidate_id":pair["candidate_id"],"actual":actual["actual"],
                     "reference":original,"challenger":challenger})
    coverage.update(paired=len(rows),ranked=0)
    summary = {}
    if rows:
        common = [row for row in rows if row["reference"]["log_loss"] is not None]
        for model in ("reference","challenger"):
            losses = [row[model]["log_loss"] for row in rows]
            infinite = losses.count(None)
            summary[model] = {"crps":mean(row[model]["crps"] for row in rows),
                              "log_loss":"infinite" if infinite else mean(losses),
                              "infinite_log_loss_count":infinite,
                              "common_finite_log_loss":mean(row[model]["log_loss"] for row in common) if common else None,
                              **{key:mean(row[model][key] for row in rows) for key in ("zero","five_plus")}}
        summary.update(common_finite_pairs=len(common),observed_zero=mean(row["actual"]==0 for row in rows),
                       observed_five_plus=mean(row["actual"]>=5 for row in rows))
    return {"sidecar_sha256":core.digest(sidecar),"official_grade_sha256":core.digest(grade),
            "model_sha256":sidecar["model_sha256"],"coverage":dict(coverage),"summary":summary,"rows":rows}


def freeze_archive(archive, plan):
    """Proposed explicit post-finalize hook, never called by the deployed runner."""
    if plan["sport"] != "NHL":
        return "UNSUPPORTED_SPORT"
    key = name(plan)
    prefix = f"research/nhl-sog-80-20/{key}"
    if archive.get(prefix+".json") is not None:
        return "EXISTING_SIDECAR"
    seal = archive.get(f"seals/{key}.json")
    checked = archive.get(f"seals/{key}.check.json")
    deadline = core.instant(plan["deadline"])
    at = archive.clock()
    try:
        if (not seal or not checked or checked["on_time"] is not True
                or checked["sha256"] != core.digest(seal) or seal["plan"] != plan
                or not core.instant(seal["sealed_at"]) <= core.instant(checked["observed_at"]) <= at < deadline):
            return "NO_ON_TIME_EMPIRICAL_SEAL"
        refs = {stage["result"]["model_sha256"] for stage in seal["events"].values()
                if stage["result"]["rows"]}
        models = {ref: get_valid(archive, "models", ref) for ref in refs}
        sidecar = freeze(seal, at, models)
    except (EvidenceError, OSError, ValueError, TypeError, KeyError, AttributeError):
        return "EMPIRICAL_ORIGIN_INVALID"
    ref = archive.put(prefix+".json",sidecar)
    readback = archive.get(prefix+".json")
    read_at = archive.clock()
    if read_at >= deadline or readback != sidecar:
        return "SIDECAR_MISSED_DEADLINE_OR_UNREADABLE"
    archive.put(prefix+".ready.json",{"sha256":ref,"read_at":core.stamp(read_at)})
    return "FROZEN"


def grade_archive(archive, plan, official_grade):
    """Consume the normal report already graded by the host. No source fetch."""
    prefix = f"research/nhl-sog-80-20/{name(plan)}"
    sidecar = archive.get(prefix+".json")
    ready = archive.get(prefix+".ready.json")
    if (not sidecar or not ready or ready["sha256"] != core.digest(sidecar)
            or core.instant(ready["read_at"]) >= core.instant(plan["deadline"])):
        return {"status":"SIDECAR_UNAVAILABLE"}
    result = compare(sidecar,official_grade)
    archive.put(prefix+f".comparison-{core.digest(result)}.json",result)
    return result
