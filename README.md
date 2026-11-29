# CS341-TuamYang

ระบบข้อมูลน้ำท่วมรายชั่วโมงของแขวงอนุสาวรีย์ เขตบางเขน ที่รวมระดับน้ำในคลอง เซนเซอร์วัดน้ำบนถนน และเรื่องร้องเรียนจากประชาชน
เพื่อตรวจว่าสัญญาณจากแต่ละแหล่งไปด้วยกันหรือไม่

CS341 Big Data Engineering · Term Project (Final) · ภาคเรียนที่ 1/2569

> ระบบนี้ใช้ศึกษาข้อมูลย้อนหลัง ไม่ใช่ระบบเตือนภัย กรุณาติดตามประกาศจากสำนักการระบายน้ำ กทม. และกรมป้องกันและบรรเทาสาธารณภัย

## สารบัญ

- [ปัญหาและคำถาม](#ปัญหาและคำถาม)
- [Architecture](#architecture)
- [แหล่งข้อมูล](#แหล่งข้อมูล)
- [โครงสร้าง repository](#โครงสร้าง-repository)
- [วิธีติดตั้งและทดลองรัน](#วิธีติดตั้งและทดลองรัน)
- [รันกับข้อมูลจริงและ AWS](#รันกับข้อมูลจริงและ-aws)
- [Configuration](#configuration)
- [คุณภาพข้อมูลและหลักฐาน](#คุณภาพข้อมูลและหลักฐาน)
- [ผลลัพธ์หลัก](#ผลลัพธ์หลัก)
- [การตัดสินใจเชิงวิศวกรรม](#การตัดสินใจเชิงวิศวกรรม)
- [ทีมและผลงาน](#ทีมและผลงาน)
- [ข้อจำกัดและงานต่อ](#ข้อจำกัดและงานต่อ)
- [เอกสารที่เกี่ยวข้อง](#เอกสารที่เกี่ยวข้อง)

## ปัญหาและคำถาม

น้ำท่วมขังในกรุงเทพฯ เกิดจากฝน ระดับน้ำในคลอง และการระบายน้ำพร้อมกัน ข้อมูลที่ช่วยตอบว่าน้ำขังที่ไหนและนานแค่ไหนมีอยู่แล้ว
แต่กระจายอยู่ใน 3 ระบบที่วัดคนละหน่วยและคนละความถี่ เรารวม 3 แหล่งนี้เป็นตารางรายชั่วโมงของแขวงอนุสาวรีย์
ตั้งแต่ 29 ก.ย. 2569 เวลา 15:00 น. ถึง 27 พ.ย. 2569 เวลา 23:00 น. (1,425 ชั่วโมง)

![CLD](docs/architecture/CS341-TuamYang_CLD.png)

CLD ปรับจาก Proposal เส้นหนาคือ 3 ความสัมพันธ์ที่เราศึกษา

- **Q1** เมื่อฝนตกในแขวงอนุสาวรีย์ ปริมาณฝน (r1h, r3h) และระยะตลิ่งคงเหลือ (freeboard คือระยะจากผิวน้ำถึงขอบตลิ่ง)
  ระดับใดที่ทำให้ถนนมีน้ำขังตั้งแต่ 10 ซม. และขังนานกี่ชั่วโมง
- **Q2** รายงานน้ำท่วมใน Traffy Fondue ของแขวงตรงกับช่วงที่เซนเซอร์บนถนนเจอน้ำมากแค่ไหน
  และรายงานที่อยู่ห่างเซนเซอร์เกิน 500 ม. กระจุกอยู่ตรงไหน

Q3 ใน Proposal (เกณฑ์คำแนะนำรายตำแหน่ง) ถูกตัด เพราะเมื่อเหลือแขวงเดียว มีเหตุการณ์น้ำขังเพียง 18 ครั้ง ไม่พอตั้งเกณฑ์

## Architecture

![Final Architecture](docs/architecture/CS341-TuamYang_Architecture_Final.png)

ไฟล์ต้นฉบับ: [`.drawio`](docs/architecture/CS341-TuamYang_Architecture_Final.drawio) · [`.svg`](docs/architecture/CS341-TuamYang_Architecture_Final.svg)

| ขั้น | สิ่งที่เกิดขึ้น |
|---|---|
| 1 | EventBridge Scheduler เรียก Lambda ดึงข้อมูลตามรอบ: ThaiWater ระดับน้ำทุก 15 นาทีและฝนทุกชั่วโมง, POPNIX วันละครั้ง 00:30 น., Traffy วันละครั้ง 01:15 น. |
| 2 | Lambda ของแต่ละแหล่งเก็บผลจาก API ไว้ใน `raw/` โดยไม่แก้ไข และเขียน batch ใหม่ลง `incoming/` |
| 3–4 | ไฟล์ใหม่ใน `incoming/` ทำให้ EventBridge rule สั่ง Step Functions `tuamyang-prod-pipeline` |
| 5 | Step Functions เรียก Lambda ตัวเดียวทีละขั้น: `CheckBatch → ValidateBatch → TransformBatch → PublishBatch → VerifyBatch` ถ้าไม่ผ่านไป `QuarantineBatch` |
| 6 | เครื่องของเรา sync เฉพาะ `trusted/` แบบอ่านอย่างเดียว ([`scripts/refresh_web_data.sh`](scripts/refresh_web_data.sh)) |
| 7 | สร้างตาราง curated รายชั่วโมงของแขวง ผลวิเคราะห์ Q1–Q2 และ JSON สำหรับเว็บ |
| 8 | เมื่อ merge เข้า `main` GitHub Actions รันชุดทดสอบ แล้ว deploy stack ด้วย AWS SAM ผ่าน IAM role แบบ OIDC (ต้องมีคนอนุมัติ environment `production`) |

ทรัพยากรบน AWS ทั้งหมดอยู่ใน [`template.yaml`](template.yaml) (region `ap-southeast-1`, stack `tuamyang-prod`) และ state machine อยู่ใน [`statemachine/pipeline.asl.json`](statemachine/pipeline.asl.json)

| Prefix ใน S3 | เก็บอะไร |
|---|---|
| `raw/` | ผลจาก API ทุกครั้ง ไม่แก้ไข ใช้ประมวลผลใหม่ได้ |
| `incoming/` | batch ใหม่ที่รอตรวจ (ไฟล์ใหม่ที่นี่เป็นตัวเริ่ม pipeline) |
| `trusted/{dataset}/dt=YYYY-MM-DD/` | แถวที่ผ่านการตรวจ เป็น JSON Lines |
| `quarantine/{dataset}/dt=YYYY-MM-DD/` | batch ที่ไม่ผ่าน พร้อมรายงานเหตุผล |
| `processed/` | รายงานผลตรวจและ `_SUCCESS.json` / `_QUARANTINED.json` ของแต่ละ batch (ใช้กันประมวลผลซ้ำ) |

สิ่งที่เปลี่ยนจาก Initial Architecture ใน Proposal

| เดิม | ตอนนี้ | เหตุผล |
|---|---|---|
| AWS Academy Learner Lab | บัญชี AWS ของทีม deploy ผ่าน CI/CD เท่านั้น | Learner Lab หยุดงานตั้งเวลาเมื่อปิด session ข้อมูลรายชั่วโมงจะขาดช่วง |
| Glue Catalog + Athena + Iceberg/Parquet | JSON Lines ใน `trusted/` และสร้างตาราง curated ด้วย Python | ข้อมูลแขวงเดียวมี 1,425 แถว สร้างเสร็จใน 0.3 วินาที ไม่ต้องมีบริการ query ที่เสียค่าใช้จ่าย |
| ระดับน้ำ 8 สถานี หลายแขวง | สถานี BKK021 แขวงอนุสาวรีย์แขวงเดียว | มีทั้งสถานีวัดระดับคลองที่แนวเขตและเซนเซอร์บนถนนในแขวง |
| ThaiWater + Traffy | เพิ่ม POPNIX Flood เป็นแหล่งที่ 3 | ใช้วัดน้ำขังจริงแทน Traffy และได้ฝนรายชั่วโมงย้อนหลัง |
| แผนที่ความเสี่ยงและคำแนะนำ | เว็บย้อนเหตุการณ์ ติดตามรายเดือน และสถานะล่าสุดในข้อมูล | ข้อมูลไม่พอตั้งเกณฑ์คำแนะนำ |

แผนภาพฉบับ Checkpoint ยังเก็บไว้ที่ [`docs/architecture/CS341-TuamYang_Architecture_Checkpoint.png`](docs/architecture/CS341-TuamYang_Architecture_Checkpoint.png) สำหรับเทียบ

## แหล่งข้อมูล

| แหล่งข้อมูล | ข้อมูลที่ใช้ | การเข้าถึง | ช่วงที่ใช้ | key / ข้อจำกัด |
|---|---|---|---|---|
| ThaiWater (สสน.) | ระดับน้ำและความสูงตลิ่ง สถานี BKK021 คลองลาดพร้าว วัดบางบัว | `api-v3.thaiwater.net` JSON ไม่ต้องใช้ key | ทุก 10–15 นาที มีค่า 1,412 จาก 1,425 ชั่วโมง | รหัสสถานี + เวลาไทย · มีสถานีเดียว อยู่ที่แนวเขตแขวง |
| POPNIX Flood (สำนักการระบายน้ำ กทม.) | ความลึกน้ำบนถนน และฝนรายชั่วโมง | `flood.pop.in.th` endpoint ที่เว็บใช้ ไม่มีเอกสาร | เซนเซอร์ในแขวง 7 จุด (ถนน 6 + อุโมงค์ 1) ทุก 10 นาที ย้อนหลัง 60 วัน | รหัสเซนเซอร์ + เวลา · วัดได้สูงสุด 20 ซม. |
| Traffy Fondue | เรื่องร้องเรียนพร้อมพิกัดและเวลา | `publicapi.traffy.in.th` JSON ไม่ต้องใช้ key | ในแขวงช่วงศึกษา 1,473 เรื่อง เป็นเรื่องน้ำท่วม 543 เรื่อง | พิกัด → แขวง, UTC → เวลาไทย · เวลาคือเวลาที่แจ้ง |
| ขอบเขตแขวง (กรมแผนที่ทหาร ผ่าน OCHA HDX, CC BY-IGO) | polygon 169 แขวงของ กทม. | [data.humdata.org/dataset/cod-ab-tha](https://data.humdata.org/dataset/cod-ab-tha) | โหลดครั้งเดียว เก็บที่ `reference/khwaeng_boundaries.csv` | ใช้จับแขวงจากพิกัด |

ข้อตกลงรูปแบบข้อมูลอยู่ที่ [`reference/schema_contract.md`](reference/schema_contract.md) และ [`reference/traffy_schema_contract.md`](reference/traffy_schema_contract.md)

## โครงสร้าง repository

```text
.github/workflows/   CI (ทดสอบทุก PR) และ CD (deploy prod ด้วย SAM ผ่าน OIDC)
config/              ค่าตั้งต้นของแต่ละแหล่งข้อมูลและขอบเขตพื้นที่ศึกษา (study_scope.json)
src/                 ingestion (ThaiWater, POPNIX, Traffy), validation (กติกา + ขั้น Step Functions), curated
statemachine/        นิยาม state machine (pipeline.asl.json)
template.yaml        AWS SAM: S3, Lambda 4 ตัว, EventBridge, Step Functions, IAM, CloudWatch Logs
scripts/             รัน pipeline บนเครื่อง, สร้าง curated, export ข้อมูลเว็บ, refresh จาก S3, backfill
reference/           ขอบเขตแขวง, สถานี, เซนเซอร์ POPNIX ที่จับแขวงแล้ว, schema contract
data/                snapshot ข้อมูลสำหรับรันซ้ำ (data/curated/ คือตารางที่ใช้ในรายงาน)
evidence/            หลักฐานคุณภาพข้อมูล ผลวิเคราะห์ Q1–Q2 และกราฟ
web/                 เว็บ React + Three.js อ่าน JSON ใน web/public/data/
tests/               ชุดทดสอบ Python (unittest)
docs/                แผนภาพ architecture และคู่มือแต่ละส่วน
sql/                 SQL สำหรับ Athena (ยังไม่ได้ใช้บน production)
```

ข้อมูล Traffy ระดับเรื่อง (`data/trusted/traffy/` และไฟล์ทำงานที่มีข้อความร้องเรียน) อาจมีข้อมูลส่วนบุคคล จึงอยู่ใน `.gitignore` และไม่ถูก commit
ตาราง curated เก็บเฉพาะจำนวนนับ ไม่มีข้อความร้องเรียน ที่อยู่ หรือชื่อผู้แจ้ง

## วิธีติดตั้งและทดลองรัน

ต้องมี Python 3.11 ขึ้นไป (CI ใช้ 3.12) และ Node.js 18 ขึ้นไปสำหรับเว็บ
โค้ด Python ใช้แค่ standard library ไม่ต้องติดตั้ง package เพิ่ม ขั้นที่ 1–3 ไม่ต้องใช้ AWS และไม่ต้องต่ออินเทอร์เน็ต

**1. Clone และรันชุดทดสอบ**

```bash
git clone https://github.com/zero-h0ur/CS341-TuamYang.git
cd CS341-TuamYang
python -X utf8 -m unittest discover -s tests
```

ผลที่ควรได้: `Ran 247 tests ... OK`

**2. รัน pipeline ตรวจข้อมูล (Validation + Orchestration) บนเครื่อง**

```bash
python -X utf8 scripts/run_pipeline_local.py --inject-pr7-defect
```

สคริปต์จำลองขั้นของ Step Functions กับไฟล์ใน `data/incoming/` บน clone ใหม่ควรได้:

- batch ปกติ 3 ไฟล์เป็น `Published` (`WARN` หมายถึงผ่านและใช้ต่อได้ พร้อมคำเตือน เช่น ข้อมูลไม่สด)
- batch ที่จงใจใส่ค่าตลิ่งผิดเป็น `BatchQuarantined` ด้วยกติกา `bank_matches_reference`
- หัวข้อ `Replay (idempotency)` ส่งไฟล์เดิมเข้าไปซ้ำ ทุกไฟล์ต้องเป็น `Skipped`

**3. สร้างตาราง curated ผลวิเคราะห์ Q1–Q2 และกราฟ จาก snapshot**

```bash
python -X utf8 -m scripts.run_anusawari_curated --source snapshot
```

ผลที่ควรได้:

- `data/curated/anusawari_hourly/` 1,425 แถว, `flood_events/` 18 เหตุการณ์, `traffy_sensor_coverage/` 543 เรื่อง
- `evidence/analysis/q1_anusawari_analysis.json`, `q2_anusawari_analysis.json`, `analysis_summary.md` และกราฟ `fig1`–`fig4` (SVG)
- ถ้ารันบน snapshot ใน repo ไฟล์ผลลัพธ์จะไม่ต่างจากที่ commit ไว้ (`git status` ไม่มีไฟล์เปลี่ยนนอกจาก `logs/ingestion.log`)

**4. เปิดเว็บ**

```bash
cd web
npm ci
npm test          # vitest: 25 tests
npm run dev       # เปิด http://localhost:5173
```

เว็บมี 3 หน้า: ภาพรวมพร้อมสถานะล่าสุดในข้อมูล, สำรวจเหตุการณ์รายชั่วโมง (2D/3D) และติดตามรายเดือน
ข้อมูลที่เว็บใช้อยู่ใน `web/public/data/` (ถึง 28 พ.ย. 2569 เวลา 23:00 น.)
ถ้าต้องการสร้าง JSON ใหม่จากตาราง curated ให้รัน `python -X utf8 -m scripts.export_web_data` จาก root ของ repo

## รันกับข้อมูลจริงและ AWS

**ดึงข้อมูลจริงลงเครื่อง** (ต้องต่ออินเทอร์เน็ต เก็บที่ `data/raw/` และ `data/incoming/`)

```bash
python -X utf8 -m src.ingest_thaiwater --type all --backend local
python -X utf8 -m src.ingest_popnix --date 2026-11-28 --backend local
python -X utf8 -m src.backfill_traffy --start 2026-11-28 --end 2026-11-28 --backend local
```

POPNIX ดึงได้เฉพาะวันที่ปิดแล้ว (`--allow-open-day` ใช้ทดสอบเท่านั้น) และดึงย้อนหลังด้วย `--start` / `--end`
หลังดึงแล้วรัน `scripts/run_pipeline_local.py` เพื่อตรวจและสร้าง `trusted/` บนเครื่อง

**Deploy บน AWS**

ระบบบน AWS แก้ได้ทางเดียวคือ PR ที่ผ่าน CI แล้ว merge เข้า `main` workflow [`cd-prod.yml`](.github/workflows/cd-prod.yml)
จะ build และ `sam deploy` ด้วย role ที่ assume ผ่าน GitHub OIDC ไม่มี access key ถาวรใน repo หรือใน GitHub Secrets
วิธีตั้งค่าบัญชีและ OIDC ครั้งแรกอยู่ใน [`docs/cicd_setup.md`](docs/cicd_setup.md) และคู่มือทีมอยู่ใน [`docs/cicd_team_guide.md`](docs/cicd_team_guide.md)

**ดึง POPNIX ย้อนหลังผ่าน Lambda บน production** (ต้องมีสิทธิ์ invoke)

```bash
python -X utf8 scripts/invoke_popnix_backfill.py --start 2026-09-29 --end 2026-11-27
```

แต่ละวันจะเข้า Step Functions อัตโนมัติ วันที่มีข้อมูลแล้วจะถูกข้าม

**อัปเดตข้อมูลเว็บจาก production** (อ่าน S3 อย่างเดียว ต้องมี AWS CLI และสิทธิ์อ่าน bucket)

```bash
TUAMYANG_PROD_BUCKET=<prod-bucket> bash scripts/refresh_web_data.sh
```

สคริปต์ sync `trusted/` มาที่เครื่อง สร้างชั่วโมงหลังช่วงศึกษาไว้ใน `data/curated_live/` แล้ว export เข้า `web/public/data/`
โดยไม่แตะตารางใน `data/curated/` และหลักฐานใน `evidence/analysis/` ที่ใช้ในรายงาน

## Configuration

| ค่า | ที่อยู่ | ค่าเริ่มต้น / หมายเหตุ |
|---|---|---|
| `STORAGE_BACKEND` | env (`config/config.py`) | `local` บนเครื่อง, Lambda ใช้ `s3` |
| `S3_BUCKET_NAME`, `AWS_REGION` | env | bucket ของ stack และ `ap-southeast-1` |
| `POPNIX_BASE_URL`, `POPNIX_MIN_INTERVAL_SEC`, `POPNIX_TIMEOUT_SEC`, `POPNIX_RETRIES` | env (`config/popnix.py`) | เว้นช่วงขั้นต่ำ 1 วินาทีต่อ request เพื่อไม่ให้เว็บต้นทางรับภาระ |
| `TUAMYANG_PROD_BUCKET` | env | ใช้กับ `refresh_web_data.sh` เท่านั้น |
| พื้นที่และช่วงเวลาศึกษา | `config/study_scope.json` | แขวงอนุสาวรีย์ (TH100502) สถานี BKK021 |
| Parameter ของ stack | `samconfig.toml` | `Stage=prod`, `EnableStateMachine=true`, `EnableTraffyHourly` ปิดอยู่ |

ไม่มีไฟล์ secret ใน repository และไม่ต้องใช้ API key ของแหล่งข้อมูลใด

## คุณภาพข้อมูลและหลักฐาน

ทุก batch ผ่านกติกาของแหล่งนั้นก่อนเข้า `trusted/` ผลเป็น `PASS` / `WARN` / `FAIL` และ batch ที่ `FAIL` ถูกย้ายไป `quarantine/` พร้อมรายงานเหตุผล
แถวที่ใช้ไม่ได้ไม่ถูกลบ แต่ติดป้ายเหตุผลและตั้ง `usable = false` ค่าที่ถึงเพดานเซนเซอร์แสดงเป็น "≥ 20 ซม." และชั่วโมงที่ไม่มีข้อมูลเก็บเป็นค่าว่าง ไม่แทนด้วย 0
กติกาทั้งหมดอยู่ใน [`src/validation/rules.py`](src/validation/rules.py) และคำอธิบายอยู่ใน [`docs/orchestration_validation.md`](docs/orchestration_validation.md)

| หลักฐาน | ไฟล์ |
|---|---|
| ตรวจ POPNIX บน production: ดึงย้อนหลัง 60 วัน ได้ 120 batch ผ่าน 119 batch กัก 1 batch (ฝน 29 ก.ย. มีข้อมูล 5 ชั่วโมง) | ผลรัน `scripts/invoke_popnix_backfill.py` และ Step Functions บน production |
| batch ที่ถูกกักบน production รวม 91 batch (อีก 90 batch คือ ThaiWater วันที่ 14 พ.ย. ที่สถานี C.12 ส่งเวลาในอนาคต) ไม่มี execution ที่ล้มเพราะโค้ด | Step Functions `tuamyang-prod-pipeline` |
| จับแขวงด้วย point-in-polygon ได้ 99.84% ของ 90,769 เรื่องใน กทม. ช่วงศึกษา และเซนเซอร์ POPNIX ครบ 248 จุด | [`evidence/reference_spatial/spatial_quality_report.json`](evidence/reference_spatial/spatial_quality_report.json) |
| Traffy ย้อนหลัง 1 มิ.ย. 2565 – 9 พ.ย. 2569 ครบ 1,623 วัน 1,513,782 เรื่อง ไม่มีวันขาด | [`evidence/traffy/full_backfill/summary.json`](evidence/traffy/full_backfill/summary.json) |
| ตัวอย่างผลตรวจและรันซ้ำของ pipeline บนเครื่อง | [`evidence/orchestration/`](evidence/orchestration/) |
| ตาราง curated ตัวอย่าง และผลวิเคราะห์ Q1–Q2 | [`evidence/analysis/`](evidence/analysis/) |

ตัวอย่าง Traffy 100 รายงานที่ใช้ตรวจกติกาคัดกรองน้ำท่วม ([`evidence/traffy/review_100.json`](evidence/traffy/review_100.json)) ตอนนี้มีแต่ป้ายกำกับจาก AI
การตรวจโดยคนยังไม่เสร็จ จึงยังไม่มีค่า precision วิธีตรวจและคำนวณอยู่ใน [`docs/traffy_review_100.md`](docs/traffy_review_100.md)

## ผลลัพธ์หลัก

**Q1** ในช่วงที่ศึกษา ระดับน้ำในคลองบอกได้ดีกว่าปริมาณฝนว่าถนนจะมีน้ำขังหรือไม่
ทุกชั่วโมงที่คลองล้นตลิ่ง (49 ชั่วโมง) ถนนมีน้ำตั้งแต่ 10 ซม. ส่วนชั่วโมงที่ผิวน้ำต่ำกว่าตลิ่งเกิน 0.3 ม. ถนนมีน้ำไม่ถึง 2%
เกิดน้ำขัง 18 ครั้ง ครั้งที่รู้เวลาเริ่มขังนาน 1–12 ชั่วโมง ครึ่งหนึ่งไม่เกิน 2 ชั่วโมง เกณฑ์ฝนยังตั้งไม่ได้ เพราะฝนสูงสุดเพียง 5.8 มม./ชม.

![Q1](evidence/analysis/fig1_main_event_sep30_oct03.svg)

**Q2** รายงานน้ำท่วมใน Traffy ตรงกับช่วงที่เซนเซอร์ในแขวงเจอน้ำ 25.6% (139 จาก 543 เรื่อง นับช่วง ±1 ชั่วโมง)
รายงาน 59.5% อยู่ห่างเซนเซอร์ที่ใกล้ที่สุดเกิน 500 ม. กลุ่มที่ใหญ่ที่สุดอยู่ทางตะวันออกของแขวงซึ่งยังไม่มีเซนเซอร์
Traffy กับเซนเซอร์จึงใช้แทนกันไม่ได้ แต่ใช้เสริมกันได้

![Q2](evidence/analysis/fig4_q2_sensor_coverage_hotspots_map.svg)

ผลทั้งหมดเป็นความสัมพันธ์จากข้อมูล 2 เดือนของแขวงเดียว ไม่ใช่การพิสูจน์เหตุและผล รายละเอียดอยู่ใน [`evidence/analysis/analysis_summary.md`](evidence/analysis/analysis_summary.md)

## การตัดสินใจเชิงวิศวกรรม

| เรื่อง | ทางเลือก → ที่ใช้จริง | เหตุผล / trade-off |
|---|---|---|
| วิธีดึงข้อมูล | streaming → batch ด้วย EventBridge + Lambda | แหล่งข้อมูลอัปเดตทุก 10–15 นาทีหรือวันละครั้งอยู่แล้ว ข้อเสียคือ POPNIX และ Traffy ช้าไป 1 วัน |
| ที่เก็บและการแปลงข้อมูล | Glue + Athena + Iceberg → S3 JSON/JSONL และ curated ด้วย Python | ประมวลผลใหม่จาก `raw/` ได้เสมอ ไม่มีบริการที่เปิดค้าง ข้อเสียคือยัง query บน AWS ไม่ได้ |
| การจัดการข้อมูลผิด | ลบแถว → Step Functions + `quarantine/` และป้าย `usable` | รู้ว่าตัดอะไรเพราะอะไร ข้อเสียคือกติกาเวลาในอนาคตของ ThaiWater ตัดทั้ง batch |
| การ deploy | แก้บน console → SAM + GitHub Actions (OIDC) เท่านั้น | ไม่มี access key ถาวร ทุกการเปลี่ยนแปลงผ่าน review ข้อเสียคือแก้ production ช้ากว่า |

## ทีมและผลงาน

| สมาชิก | GitHub | งานหลัก | Pull requests |
|---|---|---|---|
| นายปพนพัชร์ มีวน 6709650458 | [@zero-h0ur](https://github.com/zero-h0ur) | orchestration และ validation, กติกาคุณภาพข้อมูล POPNIX, หน้าเว็บติดตามรายเดือนและสถานะล่าสุด, รีวิว PR | #12, #17, #31, #32, #40, #41 |
| นายณัษฐภาคย์ ไกรวิชญ์ชนาพร 6709650334 | [@nustapark6709650334](https://github.com/nustapark6709650334) | ตาราง curated ของแขวงอนุสาวรีย์ การวิเคราะห์ Q1–Q2 และกราฟ | #13, #15, #34 |
| นายภูรินทร์ แก้วพ่วงเสก 6709650573 | [@PhurinKaewpuangsek](https://github.com/PhurinKaewpuangsek) | CI/CD และ IaC (AWS SAM), ขอบเขตแขวงและ spatial join, Lambda POPNIX, บัญชี AWS | #14, #16, #35, #36 |
| นายรณกฤต วรลักษณ์ภักดี 6709650607 | [@ronnakrit303](https://github.com/ronnakrit303) | ดึงข้อมูล Traffy, กติกาคัดกรองน้ำท่วม, ตัวอย่าง 100 รายงาน, หน้าเว็บย้อนเหตุการณ์ | #10, #19, #20, #33 |
| นายภูริณัฐ วรรธนะธัญญา 6709650565 | [@PurinatWanthanathanya](https://github.com/PurinatWanthanathanya) | ดึงข้อมูล ThaiWater และ POPNIX, backfill, export ข้อมูลเว็บ, เว็บ 2D/3D | #7, #30, #32, #38, #39 |

การแบ่งงานดูได้จาก [Issues](https://github.com/zero-h0ur/CS341-TuamYang/issues), [Pull requests](https://github.com/zero-h0ur/CS341-TuamYang/pulls?q=is%3Apr+is%3Amerged) และ [Project Board](https://github.com/users/zero-h0ur/projects/6)

**การใช้ AI** ทุกงานใช้ AI (Claude, Gemini, ChatGPT) เป็นตัวช่วยวางแผน เขียนโค้ด และรีวิว
งานจาก AI ต้องผ่านขั้นเดียวกับงานที่เราเขียนเอง คือคนที่รับผิดชอบต้องอธิบายได้ ต้องผ่านชุดทดสอบ และต้องผ่าน review ใน PR ก่อน merge
ตัวเลขในรายงานคำนวณซ้ำจากข้อมูลใน repository รายละเอียดอยู่ในรายงาน Final หัวข้อ 6

## ข้อจำกัดและงานต่อ

- กติกาเวลาในอนาคตของ ThaiWater ตัดทั้ง batch เมื่อสถานีเดียวผิด ข้อมูล BKK021 วันที่ 14 พ.ย. จึงหายไปด้วย
  งานต่อคือให้ตัดเฉพาะสถานีที่ผิด แล้วประมวลผล 90 batch นี้ใหม่จาก `raw/`
- ตาราง curated และข้อมูลเว็บยังสร้างจากเครื่องของเรา งานต่อคือย้ายขึ้น AWS ให้รันตามรอบ
- SQL ใน `sql/` เขียนไว้สำหรับ Athena แต่ยังชี้ไป bucket ของ dev และไม่ได้ใช้บน production
- เวลาทำงานและค่าใช้จ่ายของ Lambda และ Step Functions บน AWS ยังไม่ได้วัด
- ผลใช้กับแขวงอนุสาวรีย์ช่วง 2 เดือนที่ฝนไม่หนักเท่านั้น เซนเซอร์บนถนนวัดได้ไม่เกิน 20 ซม.

## เอกสารที่เกี่ยวข้อง

- [Orchestration + Validation (Step Functions และกติกาตรวจข้อมูล)](docs/orchestration_validation.md)
- [CI/CD และ AWS SAM สำหรับทีม](docs/cicd_team_guide.md) · [ตั้งค่า Admin Bootstrap และ GitHub OIDC](docs/cicd_setup.md)
- [ขอบเขตแขวงและ spatial join](docs/reference_spatial.md)
- [ThaiWater: การดึงข้อมูลและที่มาของสถานี](docs/thaiwater_flow_and_story.md)
- [Traffy: ดึงย้อนหลังครบ 1,623 วัน](docs/traffy_full_backfill.md) · [ตัวอย่าง 100 รายงาน](docs/traffy_review_100.md)
- [ตาราง curated และการวิเคราะห์ (PR)](docs/pr_curated_analysis.md)
