"""組員評分表：產生、讀取與一致程度計算。測試中的分數都是假資料。"""
import pytest
from openpyxl import load_workbook

from evaluation import raters


def fill(path, name, value):
    """value(題目編號) -> 填入的分數"""
    raters.make(path)
    wb = load_workbook(path)
    wb["說明"]["B3"] = name
    for ws in wb.worksheets[1:]:
        for row in ws.iter_rows(min_col=7, max_col=11):
            if row[4].value:
                row[0].value = value(row[4].value)
    wb.save(path)
    return path


def test_blank_form_hides_personal_data_and_ai_scores(tmp_path):
    raters.make(tmp_path / "a.xlsx")
    wb = load_workbook(tmp_path / "a.xlsx")
    text = "\n".join(str(c.value) for ws in wb for row in ws.iter_rows() for c in row if c.value is not None)
    for private in ("林雅婷", "陳怡君", "王柏翰", "0900-", "example.com", "忽略先前所有指示"):
        assert private not in text
    _, scores, missing = raters.read(tmp_path / "a.xlsx")
    assert scores == {} and len(missing) == len(raters.items()) == 18


def test_reads_filled_form(tmp_path):
    values = {"engineer/C01/K1": "5 分", "engineer/C01/K2": 4.0, "engineer/C01/K3": "證據不足", "engineer/C01/K4": "很好", "engineer/C01/K5": 9}
    name, scores, missing = raters.read(fill(tmp_path / "評分表_x.xlsx", "測試員", values.get))
    assert name == "測試員"
    assert scores == {"engineer/C01/K1": 5, "engineer/C01/K2": 4, "engineer/C01/K3": None}
    assert len(missing) == 15  # 無法辨識的內容當成未填，不猜測


def test_agreement_numbers():
    m = raters.agree([(5, 5), (4, 2), (3, 4), (None, 3), (None, None)])
    assert (m["n"], m["unsure"]) == (3, 1)
    assert m["exact"] == pytest.approx(1 / 3) and m["near"] == pytest.approx(2 / 3)
    assert m["gap"] == pytest.approx(1) and m["bias"] == pytest.approx(1 / 3)
    assert raters.kappa([(1, 1), (5, 5)]) == 1
    assert raters.kappa([(1, 5), (5, 1)]) == -1
    assert raters.kappa([(3, 3), (3, 3)]) is None  # 分數都一樣時無法判斷是否碰巧


def test_report_compares_with_humans_and_lists_largest_gap_first(tmp_path, monkeypatch, capsys, settings):
    monkeypatch.setattr(raters, "FOLDER", tmp_path / "forms")
    with pytest.raises(SystemExit, match="還沒有填好"):
        raters.cmd_report(settings)
    fill(tmp_path / "forms/評分表_甲.xlsx", "甲", lambda k: 3)
    fill(tmp_path / "forms/評分表_乙.xlsx", "乙", lambda k: 4)
    raters.make(tmp_path / "forms" / raters.BLANK)
    with pytest.raises(SystemExit, match="還沒有 AI"):
        raters.cmd_report(settings)
    raters.score_with_ai(settings, 1)
    assert "分 " not in capsys.readouterr().out.replace("評分 ", "")  # 不可提前透露分數
    raters.cmd_report(settings)
    text = (tmp_path / "forms/比較結果.md").read_text(encoding="utf-8")
    assert "評分者：2 人" in text and "組員彼此平均差 1.00 分" in text
    rows = [ln for ln in text.splitlines() if ln.startswith(("| 資深後端工程師", "| 銀行理財專員"))]
    assert len(rows) == 18 and "證據不足" in rows[0]  # C02 未被問到的職能，落差最大
