# 手写本体（只根据表结构和部门文档写成，不含教师反馈里的事实）

类与主键
- 班级 Class：jw_bjxx(bh, xq)。同一个班在交易系统是 crm_xq_tj(bjbm)，在学习平台是 lms_js_zq(kcid)。
- 学期 Term：xq。2026S 暑期，2026A 秋季。
- 校区 Campus：jw_bjxx.xiaoqu。班型 ClassType：jw_bjxx.bx。授课形式 DeliveryMode：jw_bjxx.skxs。
- 主讲老师 Teacher：开课 jw_bjxx.zj_gh_ks，结课 jw_bjxx.zj_gh_js。
- 讲次 Lecture：lms_js_zq.js_xh。教材单元 Unit：见教学进度。讲义 Handout：见教学进度。

关系
- Class -在交易系统对应-> crm_xq_tj：jw_bjxx.crm_bjbm = crm_xq_tj.bjbm
- Class -在学习平台对应-> lms_js_zq：jw_bjxx.lms_kcid = lms_js_zq.kcid
- Class -由谁主讲-> Teacher；Class -使用-> Handout；Handout -讲解-> Unit；Lecture -属于-> Unit

指标
- 续费率（运营）= 续报人数 ÷ rs_qm；续费率（财务）= 续报人数 ÷ rs_kk。先求和再相除。
- 续报订单人数 rs_xb；联报人数 rs_lb。
- 正确率 = sum(dd_cs) ÷ sum(zt_cs)。
