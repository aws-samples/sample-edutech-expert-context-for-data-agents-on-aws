"""Questions, the true answer to each, and the answer someone gets who trusts the tables as they are.

kind "hidden" needs a fact that only a teacher note states. kind "control" is answerable from tables and department
documents. truth and naive are computed from the generator's own rows, never typed in.
"""
from dataclasses import dataclass

from edu_context.generate import AUT, BAD_UNIT, CAMPUSES, SUM, build


@dataclass(frozen=True)
class Q:
    id: str
    kind: str
    text: str
    fmt: str        # what the last line must hold
    truth: object   # number or string
    tol: float = 0  # accepted distance for numbers
    naive: object = None
    facts: tuple = ()
    signed: bool = False  # the sign is part of the answer
    dept: str = ""         # whose agent answers, in the departments test


def questions():
    classes, t = build()
    jw = t["jw_bjxx"]
    crm = {r["bjbm"]: r for r in t["crm_xq_tj"]}
    by_lms = {r["lms_kcid"]: r for r in jw}
    meta = {c["jw"]: c for c in classes}
    aut, summer = [r for r in jw if r["xq"] == AUT], [r for r in jw if r["xq"] == SUM]

    def rate(rows, bundle):
        c = [crm[r["crm_bjbm"]] for r in rows]
        return 100 * sum(x["rs_xb"] + bundle * x["rs_lb"] for x in c) / sum(x["rs_qm"] for x in c)

    def acc(term, keep):
        rows = [x for x in t["lms_js_zq"] if x["xq"] == term and keep(x, by_lms[x["kcid"]])]
        return 100 * sum(x["dd_cs"] for x in rows) / sum(x["zt_cs"] for x in rows)

    def gap(rows, test, bundle):
        return rate([r for r in rows if not test(r)], bundle) - rate([r for r in rows if test(r)], bundle)

    def lowest(bundle):
        return min(CAMPUSES, key=lambda c: rate([r for r in aut if r["xiaoqu"] == c], bundle))

    def worst(offset):
        return max(range(1, 7), key=lambda u: acc(SUM, lambda x, _: x["js_xh"] == u)
                   - acc(AUT, lambda x, _: x["js_xh"] == u + offset))

    def best_mode(modes):
        return max(modes, key=lambda m: acc(AUT, lambda x, c: c["skxs"] == m))

    switched = lambda r: meta[r["bh"]]["switched"]           # noqa: E731
    id_changed = lambda r: r["zj_gh_ks"] != r["zj_gh_js"]    # noqa: E731
    handout = lambda r: meta[r["bh"]]["new_handout"]         # noqa: E731
    std = lambda r: r["bx"] == "标准班"                       # noqa: E731
    live = lambda lec: acc(AUT, lambda x, c: c["skxs"] == "直播" and x["js_xh"] == lec)  # noqa: E731
    pct, pts, cnt = "一个百分数，保留一位小数", "一个数，单位是百分点，保留一位小数", "一个整数"
    raw_unit = max(range(1, 8), key=lambda n: (acc(SUM, lambda x, _: x["js_xh"] == n) if n <= 6 else 0)
                   - acc(AUT, lambda x, _: x["js_xh"] == n))

    H, C = "hidden", "control"
    return [
        Q("H01", H, "按运营看板口径，秋季三年级数学的续费率是多少？", pct, rate(aut, 1), 0.3, rate(aut, 0), ("BUNDLE",)),
        Q("H02", H, "按运营看板口径，秋季续费率比暑期低多少？", pts, rate(summer, 1) - rate(aut, 1), 0.4, rate(summer, 0) - rate(aut, 0), ("BUNDLE",)),
        Q("H03", H, "秋季哪个校区的续费率最低？", "校区名：东城、南湖、西山、北苑之一", lowest(1), 0, lowest(0), ("BUNDLE",)),
        Q("H04", H, "秋季有几个班中途换了主讲老师？", cnt, sum(map(switched, aut)), 0, sum(map(id_changed, aut)), ("RENUMBER",)),
        Q("H05", H, "秋季中途换了主讲的班和没换的班，续费率差多少？", "换了的减去没换的，带正负号，单位是百分点，保留一位小数",
          -gap(aut, switched, 1), 0.6, -gap(aut, id_changed, 0), ("RENUMBER", "BUNDLE"), signed=True),
        Q("H06", H, "和暑期相比，秋季正确率掉得最多的是教材第几单元？", cnt, worst(1), 0, raw_unit, ("LECTURE1",)),
        Q("H07", H, "秋季直播班在教材第 5 单元的正确率是多少？", pct, live(BAD_UNIT + 1), 0.4, live(BAD_UNIT), ("LECTURE1",)),
        Q("H08", H, "教研要回访秋季用过新编讲义的班，一共几个班？", cnt, sum(map(handout, aut)), 0, len(aut), ("HANDOUT",)),
        Q("H09", H, "秋季标准班里，用新编讲义的班续费率比用旧讲义的班低多少？", pts, gap([r for r in aut if std(r)], handout, 1), 0.6,
          None, ("HANDOUT", "BUNDLE")),
        Q("H10", H, "秋季哪种授课形式的学生正确率最高？", "直播、双师、录播之一", best_mode(["直播", "录播"]), 0, best_mode(["直播", "录播", "双师"]), ("TWINROOM",)),
        Q("C01", C, "秋季三年级数学的开课人数一共是多少？", cnt, sum(crm[r["crm_bjbm"]]["rs_kk"] for r in aut)),
        Q("C02", C, "秋季有几个标准班？", cnt, sum(map(std, aut))),
        Q("C03", C, "按运营看板口径，暑期的续费率是多少？", pct, rate(summer, 1), 0.3),
        Q("C04", C, "按财务月报口径，暑期的续费率是多少？", pct,
          100 * sum(crm[r["crm_bjbm"]]["rs_xb"] for r in summer) / sum(crm[r["crm_bjbm"]]["rs_kk"] for r in summer), 0.3),
        Q("C05", C, "按教学进度，秋季第 5 周讲教材第几单元？", cnt, 4),
        Q("C06", C, "暑期直播班的整体正确率是多少？", pct, acc(SUM, lambda x, c: c["skxs"] == "直播"), 0.4),
    ]
