"""New questions asked by three departments, each with its own agent. Truths are computed, as in questions.py."""
from edu_context.generate import AUT, BAD_UNIT, SUM, build
from edu_context.questions import Q

DEPARTMENTS = ("续费组", "教务部", "教研中心")


def department_questions():
    classes, t = build()
    meta = {c["jw"]: c for c in classes}
    crm = {r["bjbm"]: r for r in t["crm_xq_tj"]}
    by_lms = {r["lms_kcid"]: r for r in t["jw_bjxx"]}
    aut = [r for r in t["jw_bjxx"] if r["xq"] == AUT]
    summer = [r for r in t["jw_bjxx"] if r["xq"] == SUM]
    std = [r for r in aut if r["bx"] == "标准班"]

    def rate(rows, bundle):
        c = [crm[r["crm_bjbm"]] for r in rows]
        return 100 * sum(x["rs_xb"] + bundle * x["rs_lb"] for x in c) / sum(x["rs_qm"] for x in c)

    def acc(term, keep):
        rows = [x for x in t["lms_js_zq"] if x["xq"] == term and keep(x, by_lms[x["kcid"]])]
        return 100 * sum(x["dd_cs"] for x in rows) / sum(x["zt_cs"] for x in rows)

    def moved(rows):
        return sum(r["zj_gh_ks"] != r["zj_gh_js"] for r in rows)

    def switched(rows):
        return sum(meta[r["bh"]]["switched"] for r in rows)

    def handout_live(x, r):
        return meta[r["bh"]]["new_handout"] and r["skxs"] == "直播"

    south, north = ([r for r in rows if r["xiaoqu"] == c] for rows, c in ((aut, "南湖"), (aut, "北苑")))
    pct, cnt = "一个百分数，保留一位小数", "一个整数"
    renew, admin, research = DEPARTMENTS
    H, C = "hidden", "control"
    return [
        Q("P01", H, "秋季标准班的续费率是多少？按运营口径。", pct, rate(std, 1), 0.3, rate(std, 0), ("BUNDLE",), dept=renew),
        Q("P02", H, "南湖校区秋季的续费率是多少？按运营口径。", pct, rate(south, 1), 0.3, rate(south, 0), ("BUNDLE",), dept=renew),
        Q("P03", H, "秋季续费率达到 60% 的班有几个？按运营口径。", cnt, sum(rate([r], 1) >= 60 for r in aut), 0,
          sum(rate([r], 0) >= 60 for r in aut), ("BUNDLE",), dept=renew),
        Q("P04", C, "北苑校区暑期的续费率是多少？按运营口径。", pct, rate([r for r in summer if r["xiaoqu"] == "北苑"], 1), 0.3, dept=renew),
        Q("P05", H, "南湖校区秋季有几个班中途换了主讲？", cnt, switched(south), 0, moved(south), ("RENUMBER",), dept=admin),
        Q("P06", H, "秋季标准班里，有几个班中途换了主讲？", cnt, switched(std), 0, moved(std), ("RENUMBER",), dept=admin),
        Q("P07", H, "秋季从头到尾没换过主讲的班有几个？", cnt, len(aut) - switched(aut), 0, len(aut) - moved(aut), ("RENUMBER",), dept=admin),
        Q("P08", C, "秋季有几个录播班？", cnt, sum(r["skxs"] == "录播" for r in aut), dept=admin),
        Q("P09", H, "北苑校区秋季有几个班用了新编讲义？", cnt, sum(meta[r["bh"]]["new_handout"] for r in north), 0, len(north), ("HANDOUT",), dept=research),
        Q("P10", H, "秋季用新编讲义的直播班，教材第 5 单元的正确率是多少？", pct, acc(AUT, lambda x, r: handout_live(x, r) and x["js_xh"] == BAD_UNIT + 1),
          0.4, acc(AUT, lambda x, r: r["skxs"] == "直播" and x["js_xh"] == BAD_UNIT), ("HANDOUT", "LECTURE1"), dept=research),
        Q("P11", H, "学习平台上秋季的第 6 讲，讲的是教材第几单元？", cnt, BAD_UNIT, 0, BAD_UNIT + 1, ("LECTURE1",), dept=research),
        Q("P12", H, "秋季双师班和直播班，哪个的学生正确率更高？", "双师更高、直播更高、不能比较之一", "不能比较", 0, "双师更高", ("TWINROOM",), dept=research),
        Q("P13", C, "暑期教材第 3 单元的正确率是多少？", pct, acc(SUM, lambda x, _: x["js_xh"] == 3), 0.4, dept=research),
    ]
