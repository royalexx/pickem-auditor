import json
import math
import subprocess
import sys

import pytest
from scipy.stats import binom, nbinom

from research.nhl_goalie_integrated.model import CountArm, IntegratedStart, forecast_packet


def synthetic_packet():
    arms = []
    for p in (.65,.72):
        arms.append({"shots": {"family":"negative_binomial","shape":4.,"p":p},
                     "saves": {"family":"negative_binomial","shape":4.,"p":p/(p+(1-p)*.8)},
                     "conditional_save_probability":.8})
    return {"game":"fixture","team":"A","start_probabilities":{"1":.55,"2":.35,"other":.1},
            "conditional_rows":[{"gid":"fixture","team":"A","player":"1","conditioning":"starter",
                                 "models":arms,"confidence":None}]}


def test_synthetic_joint_factorization_and_missing_status():
    law = IntegratedStart({"1":.55,"2":.35,"other":.1},
                          {"1":(CountArm(4.,.65,.8),CountArm(4.,.72,.8))})
    conditional = .5*(nbinom.pmf(3,4,.65)+nbinom.pmf(3,4,.72))*binom.pmf(2,3,.8)
    result = law.score("1",(3,2),"joint_50_50")
    assert result["conditional_log_loss"] == pytest.approx(-math.log(conditional))
    assert result["joint_log_loss"] == pytest.approx(-math.log(.55*conditional))
    assert law.score("2",(0,0),"history")["status"] == "CONDITIONAL_ARM_UNAVAILABLE"
    assert law.score("unexpected",(0,0),"history")["status"] == "OTHER_STARTER"
    assert law.score(None,None,"history")["status"] == "START_OUTCOME_UNKNOWN"
    assert law.score("1",None,"history")["status"] == "COUNT_OUTCOME_UNKNOWN"
    assert law.score("1",(2,3),"history")["joint_log_loss"] == math.inf


def test_cli_is_outcome_free_and_preserves_nonstart(tmp_path):
    packet = synthetic_packet()
    source = tmp_path/"synthetic.json"
    source.write_text(json.dumps(packet))
    run = [sys.executable,"-m","research.nhl_goalie_integrated.forecast",str(source)]
    result = json.loads(subprocess.check_output(run))
    assert result["partition"] == {"named_with_counts":.55,"named_without_counts":.35,"other":.1}
    assert result["named"]["1"]["nonstart"] == pytest.approx(.45)
    assert result["named"]["2"]["start_and_shots_30_plus"] is None
    assert result["named"]["1"]["start_and_saves_25_plus"] == pytest.approx(
        .55*nbinom.sf(24,4,.65/(.65+.35*.8)))
    with pytest.raises(ValueError,match="forecast-only"):
        forecast_packet(dict(packet,actual=3),"history")
    packet["conditional_rows"][0]["team"] = "Wrong"
    with pytest.raises(ValueError,match="fixture team"):
        forecast_packet(packet,"history")


def test_synthetic_conditional_zero_tail_and_count_score():
    law = IntegratedStart({"1":.55,"other":.45},{"1":(CountArm(4.,.65,.8),CountArm(4.,.72,.8))})
    r = law.conditional_diagnostics("1",(0,0),"history")
    assert r["shots"]["zero"] == pytest.approx(nbinom.pmf(0,4,.65))
    assert r["shots"]["log_loss"] == pytest.approx(-math.log(r["shots"]["zero"]))
    assert r["shots"]["upper"] == pytest.approx(nbinom.sf(29,4,.65))
    assert law.conditional_diagnostics("other",(0,0),"history") is None
