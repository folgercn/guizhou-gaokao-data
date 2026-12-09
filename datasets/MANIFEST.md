# 公开数据集文件清单与官方溯源表

导出时间：2026-12-09 10:25:40 CST

## 一、导出文件校验清单

| 文件路径 | 说明 | 记录数 | 体积 | SHA-256 |
| --- | --- | ---: | ---: | --- |
| `excel/贵州省2025年高考普通类投档录取汇总.xlsx` | 2025年普通类投档/录取汇总（物理+历史） | 38,212 | 3.77 MB | `46103319c5c0798c45a9a3e30616564ca554d488ca755c409714523b32fb8406` |
| `excel/贵州省2026年高考普通类投档录取汇总.xlsx` | 2026年普通类投档/录取汇总（物理+历史） | 39,463 | 3.82 MB | `d7113090ac89b98d51586bc72c19ab1a0654dac6fdf04f2cb0be628a5c951895` |
| `excel/贵州省2025-2026年高考普通类一分一段表.xlsx` | 2025-2026年贵州普通类一分一段表 | 2,407 | 81.81 KB | `8112994efbf33bc82391c64873554e85a382a5c51079bafaf287adca5d8bcda2` |
| `excel/全国普通高校基础信息与专业目录.xlsx` | 全国普通高校基础信息与国家专业目录 | 5,763 | 288.28 KB | `1524c7c646b16996be9c8f19c9b60d2e7da7ad08453eec3b2f7ddb9ff0825b7c` |
| `sql/00_schema.sql` | 公开 SQL 标准建表脚本与2025/2026对比视图 | 10 | 6.42 KB | `08fae12b5b7a4db01749e47f8fc05deb4e97cd6d0af5f24eb8ee37aef180c62d` |
| `sql/01_colleges_and_majors.sql` | 院校库+专业目录+院校排名+数据源 SQL | 13,121 | 1.58 MB | `2fb13d12536ce5c7d6f65f997d89edd694c148a4c91d325dd86a1c5f5e542d09` |
| `sql/02_score_segments_2025_2026.sql` | 2025-2026 一分一段 SQL | 2,407 | 143.89 KB | `2929d43fb39bac04df25d7f2f948beceba239b702b03103271e8f139bb9b4530` |
| `sql/03_admission_results_2025.sql` | 2025年投档/录取结果 SQL | 38,212 | 11.73 MB | `e168679df119101b47167dd2c841afad6d91b7c6ce55a85b92430cd27653db4b` |
| `sql/04_admission_results_2026.sql` | 2026年投档/录取结果 SQL | 39,463 | 12.35 MB | `ee44528ec1d1b17103e0e4aadcc14fb4800ea3441258e90e69bfcf2770ed1e3f` |
| `sql/05_enrollment_plans_2026.sql` | 2026 招生计划 SQL（物理全量/历史部分） | 22,101 | 3.09 MB | `2096670a9bd61a849a6c0da0bb6c099438a7435dd0efc88859e28cbe15b28bb6` |
| `sql/optional/06_charter_facts_and_major_metrics.sql.gz` | 可选扩展：章程避坑事实与专业满意度 SQL（压缩包） | 149,405 | 6.05 MB | `5b3e76c301998e5a59e10031c404d23e135e4e52f9797ddf9abfe3188c1792b8` |
| `site_db/guizhou_gaokao_site_public.sql.gz` | 脱敏完整网站业务库快照（20张公共表） | 442,679 | 25.49 MB | `5bf11c1700a3f5825edc3615a2e69c16f515b9e279fa924224abed76a349399e` |

## 二、官方 PDF 原件溯源（投档/录取 32 份 + 一分一段 4 份）

| 文档标题 | 类别 | 官方源地址 | 原件 SHA-256 |
| --- | --- | --- | --- |
| 贵州省2025年高考普通类本科批投档情况（首选科目历史） | 录取结果 | http://zsksy.guizhou.gov.cn/ygpt/tdqk/202507/P020250723361496543916.pdf | `2dd33aaa87bee26d82b7907c265ec6b6ee516f8d738998bcfd557c8b715571a6` |
| 贵州省2025年高考普通类本科批投档情况（首选科目物理） | 录取结果 | http://zsksy.guizhou.gov.cn/ygpt/tdqk/202507/P020250722698227709890.pdf | `7b7a0b0e28fe829b5bd859e7a9b90bc66c75fa1bf86d0c2a1b55d73c1f8ff08d` |
| 贵州省2025年高考普通类本科提前批A段录取情况（首选科目历史） | 录取结果 | http://zsksy.guizhou.gov.cn/ygpt/lqqk/202507/P020250716671690992797.pdf | `734e045d26a839a4076fbd71e12ae833fa26beda878a19fc2dde5b74f790d7ce` |
| 贵州省2025年高考普通类本科提前批A段录取情况（首选科目物理） | 录取结果 | http://zsksy.guizhou.gov.cn/ygpt/lqqk/202507/P020250716671690916966.pdf | `538c723548a00b51defededf744083601384742206b4c6e6789a490ef56ae7fb` |
| 贵州省2025年高考普通类本科提前批B段录取情况（首选科目历史） | 录取结果 | http://zsksy.guizhou.gov.cn/ygpt/lqqk/202507/P020250718827585216962.pdf | `ebcfc9d474cf3c7dfe835c3f8320e2134a0d5b3c578b8ee52ac5431d42302da1` |
| 贵州省2025年高考普通类本科提前批B段录取情况（首选科目物理） | 录取结果 | http://zsksy.guizhou.gov.cn/ygpt/lqqk/202507/P020250718827585145286.pdf | `696ae33572f69d7ebf03d4afb5ccc7070b476b9c351547d6d89d8456590b8081` |
| 贵州省2025年高考普通类本科提前批C段投档情况（首选科目历史） | 录取结果 | http://zsksy.guizhou.gov.cn/ygpt/tdqk/202507/P020250719501527579567.pdf | `7b2d97f6199b54d2d152c7454bf1ddc210aeabad771c3753a6add624e9cdba12` |
| 贵州省2025年高考普通类本科提前批C段投档情况（首选科目物理） | 录取结果 | http://zsksy.guizhou.gov.cn/ygpt/tdqk/202507/P020250719501527501764.pdf | `cb8b3d7dc30baa7788d8fe1702706178391afdcb6c2756e2b3636d9159d28424` |
| 贵州省2025年高考普通类高职(专科)批投档情况（首选科目历史） | 录取结果 | http://zsksy.guizhou.gov.cn/ygpt/tdqk/202508/P020250811355294699801.pdf | `c7296923bc3a6a54be9c853dbea05b9519dff85631e60ae3ff5d17c0274e852e` |
| 贵州省2025年高考普通类高职(专科)批投档情况（首选科目物理） | 录取结果 | http://zsksy.guizhou.gov.cn/ygpt/tdqk/202508/P020250811355294531458.pdf | `b530e9dbe46543cb71c7fe1cbbe948f153018012b786996d0d022fe0be99af66` |
| 贵州省2025年高考高职（专科）提前批录取情况（首选科目历史） | 录取结果 | http://zsksy.guizhou.gov.cn/ygpt/lqqk/202508/P020250808842529223256.pdf | `ddd8e6a297f169f61ccbca981c4a54f576ad2f9091373cd08381020add643bd3` |
| 贵州省2025年高考高职（专科）提前批录取情况（首选科目物理） | 录取结果 | http://zsksy.guizhou.gov.cn/ygpt/lqqk/202508/P020250808842529148014.pdf | `8c4680f3545a005ebff82945c79a8dfe68f6a67e12377875c999f7cdb60cf198` |
| 贵州省2026年高考普通类本科批征集志愿投档情况（首选科目历史） | 录取结果 | http://zsksy.guizhou.gov.cn/ygpt/tdqk/202607/P020260724779039009631.pdf | `f6b7002c2c82028fbaf2a64554ab149427b6de6b8d57e172b29a13a15d92aea4` |
| 贵州省2026年高考普通类本科批征集志愿投档情况（首选科目物理） | 录取结果 | http://zsksy.guizhou.gov.cn/ygpt/tdqk/202607/P020260724779039082729.pdf | `c971e0f1297b28cbc2a4392f8e25b438b644ad548520526c9ae5a5b5a0c3a402` |
| 贵州省2026年高考普通类本科批投档情况（首选科目历史） | 录取结果 | http://zsksy.guizhou.gov.cn/ygpt/tdqk/202607/P020260722030944182850.pdf | `fb060cb9b8e2363aad41f338e42d75eacf4b84528c311aad4694debc128954cf` |
| 贵州省2026年高考普通类本科批投档情况（首选科目物理） | 录取结果 | http://zsksy.guizhou.gov.cn/ygpt/tdqk/202607/P020260722030944314487.pdf | `ac521f3b78fcb05858df994543bad5db3e29906dcbc3a07fc9c37c1ff8079d7d` |
| 贵州省2026年高考普通类本科批第2次征集志愿投档情况（首选科目历史） | 录取结果 | http://zsksy.guizhou.gov.cn/ygpt/tdqk/202607/P020260727395608961836.pdf | `fd2f7048147fee12468e620b7e5f96f6398f239910bcf0f055f8c78668cb58bc` |
| 贵州省2026年高考普通类本科批第2次征集志愿投档情况（首选科目物理） | 录取结果 | http://zsksy.guizhou.gov.cn/ygpt/tdqk/202607/P020260727395609012543.pdf | `2f0c1bf6b3164e9ebbd555604dbbb2c8e8e1e64ea2e8e77928457e6db85e2b79` |
| 贵州省2026年高考普通类本科提前批A段录取情况（首选科目历史） | 录取结果 | http://zsksy.guizhou.gov.cn/ygpt/lqqk/202607/P020260715628636905481.pdf | `0d3477866db90d927f921e2321589cec01ab0d07ef61bfcfdcd3d44923288690` |
| 贵州省2026年高考普通类本科提前批A段录取情况（首选科目物理） | 录取结果 | http://zsksy.guizhou.gov.cn/ygpt/lqqk/202607/P020260715628636974125.pdf | `da0c9dc07f9317a1edfa3f95fe9a434858412807145e57778bd150e1278db2d5` |
| 贵州省2026年高考普通类本科提前批B段录取情况（首选科目历史） | 录取结果 | http://zsksy.guizhou.gov.cn/ygpt/lqqk/202607/P020260717780373554842.pdf | `580af40ab82fc1215055bcfe5585d559f2d5b09a6cdf16b491823b3848c2cee2` |
| 贵州省2026年高考普通类本科提前批B段录取情况（首选科目物理） | 录取结果 | http://zsksy.guizhou.gov.cn/ygpt/lqqk/202607/P020260717780373592715.pdf | `824781c0729fb13521a7775890c8a931850d4d5bb2163a704bb3263c246972ec` |
| 贵州省2026年高考普通类本科提前批C段投档情况（首选科目历史） | 录取结果 | http://zsksy.guizhou.gov.cn/ygpt/tdqk/202607/P020260718428898524625.pdf | `701be40779ac49b5a8a18f6b659f8ddb05ddf568b27b101dc34c071cdff93bbf` |
| 贵州省2026年高考普通类本科提前批C段投档情况（首选科目物理） | 录取结果 | http://zsksy.guizhou.gov.cn/ygpt/tdqk/202607/P020260718428898570453.pdf | `a5ed76c11d2a80c87eec6d86639a123b874d8f0d6d6e2c46ae4a9ffa94d4b354` |
| 贵州省2026年高考普通类高职（专科）批征集志愿投档情况（首选科目历史） | 录取结果 | http://zsksy.guizhou.gov.cn/ygpt/tdqk/202608/P020260810418934818011.pdf | `0c0feb3d2cd2904862ec76e0afefd426ab18992320cd57a0174698b1c19639a9` |
| 贵州省2026年高考普通类高职（专科）批征集志愿投档情况（首选科目物理） | 录取结果 | http://zsksy.guizhou.gov.cn/ygpt/tdqk/202608/P020260810418934883491.pdf | `cc6374d42cf320c36b91938348e83ed611a6ff6f99220e9847e49d38d2d35561` |
| 贵州省2026年高考普通类高职（专科）批投档情况（首选科目历史） | 录取结果 | http://zsksy.guizhou.gov.cn/ygpt/tdqk/202608/P020260807674601897899.pdf | `630ca055ed4ae0c4bd8996cd830612ae6168513f90b168a980f30f6f4cef726f` |
| 贵州省2026年高考普通类高职（专科）批投档情况（首选科目物理） | 录取结果 | http://zsksy.guizhou.gov.cn/ygpt/tdqk/202608/P020260807674602037470.pdf | `7c09d17e9a930fc984010f842ee83224a1f019d7f5374c7289707408094156bc` |
| 贵州省2026年高考普通类高职（专科）批第2次征集志愿投档情况（首选科目历史） | 录取结果 | http://zsksy.guizhou.gov.cn/ygpt/tdqk/202608/P020260812369091504244.pdf | `705a72e0c97e74f1b09f8f553daba6706f2800ffc138ac0ecb72c3cd20560fdc` |
| 贵州省2026年高考普通类高职（专科）批第2次征集志愿投档情况（首选科目物理） | 录取结果 | http://zsksy.guizhou.gov.cn/ygpt/tdqk/202608/P020260812369091562655.pdf | `8abca875fa3fe60c3d9a633fe68a015fb1d4209c7173470aa5a012f9404e4196` |
| 贵州省2026年高考普通类高职（专科）提前批录取情况（首选科目历史） | 录取结果 | http://zsksy.guizhou.gov.cn/ygpt/lqqk/202608/P020260806401271247921.pdf | `de1cf841a9d2de2f252833685bea3fabcfca9da963e99d357cbbe474a4afecfb` |
| 贵州省2026年高考普通类高职（专科）提前批录取情况（首选科目物理） | 录取结果 | http://zsksy.guizhou.gov.cn/ygpt/lqqk/202608/P020260806401271286203.pdf | `239d6588caa91ec5ef79ddcf6637edfdc41ed24f328f10e8fbe32308193e6e88` |
| 贵州省2025年高考普通类分数段统计表(首选科目历史) | 一分一段 | http://zsksy.guizhou.gov.cn/zlxz/202603/P020250625419082410128.pdf | `7f94c224211d8260d1af7f6097c6c716a7c95900b2b2a0c4bf9383df3ac88944` |
| 贵州省2025年高考普通类分数段统计表(首选科目物理) | 一分一段 | http://zsksy.guizhou.gov.cn/zlxz/202603/P020250625419082373133.pdf | `d06b72ea4174d6fe87358f24d0f13f429cf1dec3b002a5d63ad7d11f9f99d560` |
| 贵州省2026年高考普通类分数段统计表(首选历史类) | 一分一段 | https://zsksy.guizhou.gov.cn/zlxz/202606/P020260625601945966806.pdf | `0b8cf4360336c19442eab70355617624ca87d9f4f40a65b99346ff8fb798d183` |
| 贵州省2026年高考普通类分数段统计表(首选物理类) | 一分一段 | https://zsksy.guizhou.gov.cn/zlxz/202606/P020260625601945906859.pdf | `361ae84119880307acff21018f96cd06d1c530859bf4ad6fee41f1e07099f9c4` |
