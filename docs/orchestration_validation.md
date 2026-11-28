# Orchestration + Validation (Issue #1)

Owner: นายปพนพัชร์ มีวน (@zero-h0ur)

## ภาพรวม

ไฟล์ใหม่ใน `incoming/` → EventBridge (S3 Object Created) → Step Functions `tuamyang-${Stage}-pipeline`

```text
CheckBatch ──skip/ทำไปแล้ว──► Skipped
    │
ValidateBatch ──FAIL──► QuarantineBatch ──► BatchQuarantined (Fail)
    │ PASS / WARN
TransformBatch ──► PublishBatch ──► VerifyBatch ──► Published
```

| State | ทำอะไร | เขียนที่ไหน |
|---|---|---|
| CheckBatch | อ่าน S3 key หา dataset / dt / batch_id; ถ้ามี `_SUCCESS.json` หรือ `_QUARANTINED.json` แล้ว → ข้าม (idempotent). Traffy: รอ manifest จน status ไม่ใช่ RUNNING (retry 6 ครั้ง) | – |
| ValidateBatch | รันกติกาใน `src/validation/rules.py` ได้ PASS / WARN / FAIL | `processed/<dataset>/dt=<d>/<batch_id>/validation_report.json` |
| QuarantineBatch | FAIL เท่านั้น: copy ไฟล์ต้นฉบับ + report | `quarantine/<dataset>/dt=<d>/`, `_QUARANTINED.json` |
| TransformBatch | แปลง envelope เป็น JSON Lines (1 แถว/บรรทัด) ให้ Athena อ่าน | `trusted/<dataset>/dt=<d>/<batch_id>.jsonl` (Traffy, POPNIX: 1 ไฟล์/วัน แทนที่ของเดิม) |
| PublishBatch | เขียน marker พร้อมจำนวนแถวและ warning | `processed/<dataset>/dt=<d>/<batch_id>/_SUCCESS.json` |
| VerifyBatch | อ่านกลับ: จำนวนแถวใน trusted = row_count ใน marker และ batch_id ตรง | – |

ทุก state ใช้ Lambda ตัวเดียว `src.validation.pipeline.lambda_handler` แยกด้วย `{"step": ...}` (ลดจำนวน resource/IAM)

ตาราง curated รายแขวง × รายชั่วโมง (Athena SQL) เป็นงาน #2 อ่านจาก `trusted/`.
ฝนรายชั่วโมงจากหลาย batch จะซ้อนกัน (sliding window 24 ชม.) ฝั่ง curated ใช้ `latest batch wins` ตาม `reference/schema_contract.md` 8.2

## กติกาตรวจข้อมูล

FAIL = ไม่ publish, ย้ายไป quarantine. WARN = publish ได้ แต่บันทึกใน report และ `_SUCCESS.json`

| Dataset | FAIL | WARN |
|---|---|---|
| ทุกชนิด | envelope ไม่ครบ, `envelope_version` ≠ 1.0, `record_count` ≠ จำนวนจริง, `is_mock` = true, JSON เสีย | – |
| waterlevel (live) | สถานีไม่อยู่ใน reference, key `(api_station_id, timestamp_epoch)` ซ้ำ, ค่าไม่ null < 30%, `min_bank_msl` ต่างจาก reference > 0.05 m, epoch ไม่ตรงเวลาไทย, เวลาอ่านค่าล้ำหน้าเวลาดึง > 15 นาที | ค่าเก่ากว่า 1 ชม., เวลาไม่อยู่บนกริด 10 นาที (C.12 รายชั่วโมง), ระดับน้ำนอกช่วง −3 ถึง 5 m MSL, `diff_wl_bank_m` ≠ `min_bank − ระดับน้ำ`, \|freeboard\| > 5 m, สถานีหายจาก batch |
| rain (live) | ไม่มี `series` (ไฟล์เก่านับเกิน), ฝนติดลบ, ชั่วโมงซ้ำ, สถานีที่มีข้อมูล < 50% ของสถานีที่ใช้ได้ | ฝน/ชม. > 150 mm หรือ 24 ชม. > 500 mm, `rain_24h_mm` ≠ ผลรวม 24 จุดล่าสุด, ค่าเก่ากว่า 3 ชม., บางสถานีไม่มีข้อมูล |
| traffy (รายวัน) | manifest ไม่ SUCCESS / batch_id หรือ hash ไม่ตรง, SHA-256 ของ data ไม่ตรง, ticket_id ว่างหรือซ้ำ, epoch ไม่ตรงกับ `report_date_bkk`/`hour`, รายงานไม่อยู่ในวันนั้น, `is_flood_report` ขัดกับ `flood_classification`, `flood_count` ไม่ตรง, วันปิดแล้วแต่ไม่มีรายงาน | พิกัดหาย/อยู่นอก bbox กทม. > 5%, ข้อมูล provisional, warning จาก ingestion |
| waterlevel backfill (raw/) | ไม่อยู่บนกริด 10 นาที, slot ซ้ำ, ค่าไม่ null < 30%, `min_bank_msl` ไม่ตรง reference | slot ขาดช่วง |

เกณฑ์ตัวเลขอยู่ต้นไฟล์ `src/validation/rules.py` (บางตัวดึงจาก `config/config.py`)

## ผลจากข้อมูลจริงใน repo (รันบนเครื่อง)

```bash
python -X utf8 scripts/run_pipeline_local.py --inject-pr7-defect --evidence evidence/orchestration
```

| Batch | ผล | เหตุผล |
|---|---|---|
| `waterlevel_tw-wa-20261110-002522-07161d` | Published, WARN | ดึงตอน 00:25 แต่ค่าล่าสุดของทุกสถานีเก่า 2.4–3.4 ชม. |
| `rain_tw-ra-20261110-*` (2 ไฟล์) | Published, WARN | ค่าเก่า 3.4 ชม. และสถานี กรมอุตุฯ 4 แห่ง (3709–3712) ไม่มีข้อมูลเลย |
| `waterlevel_...-dead01` (ใส่ bug ของ PR #7: `min_bank` = ระดับท้องคลอง) | BatchQuarantined | `bank_matches_reference` |
| รันซ้ำทุกไฟล์ | Skipped | idempotent ด้วย `_SUCCESS.json` / `_QUARANTINED.json` |

ไฟล์ backfill ของ PR #7 ก่อนแก้ (commit f1d66ba, เก็บ 1 วันไว้ที่ `tests/fixtures/`) ถูก FAIL ครบทั้ง 3 bug: กริด 15 นาที, ค่า null 100%, min_bank = ground level. ไฟล์ backfill ปัจจุบันทั้ง 8 สถานีผ่าน (PASS)

ผลลัพธ์อยู่ใน `evidence/orchestration/`. Traffy ทดสอบด้วยข้อมูลสังเคราะห์ใน unit test เพราะ payload จริงมีข้อมูลส่วนบุคคลและไม่ commit

## การอ่าน JSONL ที่มีอักขระ Unicode ในข้อความ

เมื่อใช้ข้อมูล Traffy ย้อนหลังจริง พบว่าไฟล์วันที่ `2023-04-09` มีอักขระ `U+2028`
อยู่ในข้อความรายงาน โค้ดเดิมใช้ `.splitlines()` จึงตัดข้อความภายใน JSON เป็นสองส่วน
แล้วล้มด้วย `JSONDecodeError: Unterminated string` ที่ `verify_batch`
กรณีนี้เป็นบั๊กการแบ่งบรรทัด ไม่ใช่ผลที่ตั้งใจให้เกิดจาก `--inject-pr7-defect`

แก้ให้แบ่ง JSONL ด้วยตัวขึ้นบรรทัด `\n` ในขั้น Verify, การส่งออกตัวอย่างหลักฐาน
และตัวอ่าน trusted ของ Curated เพื่อเก็บข้อความเดิมครบ รองรับ `U+0085`, `U+2028`, `U+2029`
รวมทั้งไฟล์ LF / CRLF และไฟล์ที่ไม่มีตัวขึ้นบรรทัดท้ายสุด

ทดสอบสคริปต์กับข้อมูลจริงเฉพาะวันที่ 8–10 เม.ย. 2566 จำนวน 569 / 481 / 600 รายงาน
ร่วมกับ ThaiWater สาม batch และ batch ที่จงใจใส่ข้อมูลผิด:
ได้ Published 6, BatchQuarantined 1 และ Replay เป็น Skipped ทั้ง 7 ไฟล์
Curated อ่านรายงาน Traffy ได้ครบ 1,650 รายการและข้อความตรงกับต้นฉบับ
หลักฐานที่ไม่มีข้อความรายงานหรือพิกัดอยู่ใน `evidence/orchestration/jsonl_unicode_regression.json`
การทดสอบนี้ครอบคลุมช่วงที่เคยล้ม ยังไม่ได้รัน pipeline ซ้ำทั้งประวัติหลายปี

หลังอัปเดตโค้ดให้รันคำสั่งเดิมได้ สคริปต์จะสร้าง work directory ใหม่โดยอัตโนมัติ
หากรอบก่อนล้มในขั้น Verify ให้ใช้ directory ใหม่เช่นกัน เนื่องจาก directory เดิมอาจมี
`_SUCCESS.json` จากขั้น Publish ก่อนถึง Verify ทำให้รันซ้ำแล้วข้าม batch นั้น

## POPNIX: sensor น้ำบนถนนและฝนรายชั่วโมง (Issue #22)

ข้อมูล: สำนักการระบายน้ำ กรุงเทพมหานคร ผ่าน POPNIX Flood (flood.pop.in.th) และ สสน. สำหรับข้อมูลฝนบางสถานี
ไม่ใช่ประกาศเตือนภัยทางการ

ingest (#21) เขียน 2 batch ต่อวันตามเวลาไทย ใช้ envelope มาตรฐานเดียวกับ ThaiWater/Traffy

| dataset | ไฟล์ใน incoming/ | trusted/ (1 ไฟล์ต่อวัน รันซ้ำแล้วแทนที่) | 1 แถว = |
|---|---|---|---|
| `popnix_roads` | `incoming/popnix/dt=D/popnix_roads_<batch_id>.json` | `trusted/popnix_roads/dt=D/popnix_roads_D.jsonl` | sensor x 10 นาที (00:00–23:50) |
| `popnix_rain` | `incoming/popnix/dt=D/popnix_rain_<batch_id>.json` | `trusted/popnix_rain/dt=D/popnix_rain_D.jsonl` | สถานี x ชั่วโมง |

เกณฑ์ทั้งหมดตั้งจากการสแกนข้อมูลจริง 29 ก.ย. – 27 พ.ย. 2569 (`scripts/scan_popnix_districts.py`)
POPNIX เก็บย้อนหลังได้ตั้งแต่ `2026-09-29 15:00` เท่านั้น (`api_overview.php` → `range.min`) ก่อนหน้านั้น frames ว่าง

### กติกา sensor ถนน

| กติกา / flag | เงื่อนไข | ระดับ | ผลใน trusted |
|---|---|---|---|
| `frames_step`, `frames_length`, `frames_start` | ทุก 600 วินาที, 145 ช่อง, ช่องแรก 23:50 ของวันก่อน | FAIL | – |
| `values_length`, `depth_non_negative` | 145 ค่าต่อ sensor, ค่า >= 0 หรือ null | FAIL | – |
| `NO_FRAMES` | sensor อยู่ในรายการแต่ไม่มี frames (TN.BKA.01 มี 33 จาก 60 วัน) | WARN ถ้าเกิน 20% ของ sensor | ไม่มีแถว |
| `MOSTLY_NULL` | null เกินครึ่งวัน | WARN | null คงเป็น null ไม่แปลงเป็น 0 |
| `STUCK_DAY` | ค่าเดียวกันทั้งวันและต่ำกว่า 20 ซม. (FL.WTL.08 ค้างที่ 5 ซม. 5 วัน, FL.PWT.04 ค้างที่ 10 ซม. 6 วัน) | WARN | `usable = false` |
| `LOW_VARIANCE_ALLDAY` | มีค่าทั้งวันแต่แกว่งไม่เกิน 1 ซม. (FL.SLG.01 อ่านราว 7.4 ซม. 13 วัน) | WARN | `usable = false` |
| `PLATEAU_AT_CEILING` | 20 ซม. ทั้งวัน (7 sensor ในลาดกระบัง มีนบุรี ประเวศ สวนหลวง และบางเขน ช่วง 30 ก.ย. – 7 ต.ค.) | WARN | เก็บไว้ เป็นน้ำลึกอย่างน้อย 20 ซม. |
| `DEPTH_CENSORED` | มีค่า 20 ซม. ในวันนั้น | flag | `depth_censored = true` ห้ามใช้หาค่าเฉลี่ยความลึก |
| `depth_within_ceiling` | ค่าเกิน 20 ซม. (ยังไม่เคยพบ ถ้าพบแปลว่าต้นทางเปลี่ยนสเกล) | WARN | – |
| `OUT_OF_SERVICE` | `level = off` หรือมี `msg_fail` ใน snapshot | WARN | `usable = false` |
| `snapshot_matches_day` | snapshot รายการ sensor ไม่ได้ดึงภายใน 36 ชม. หลังจบวัน (กรณี backfill) | WARN | ไม่ใช้ `level`/`msg_fail` ของ snapshot กับวันนั้น |

ทำไม 20 ซม. ทั้งวันไม่ถือเป็น sensor ค้าง: ค่าสูงสุดที่พบใน 60 วันคือ 20 พอดีทุก sensor และจำนวน sensor ที่อ่าน 20 ทั้งวันลดจาก 10 ตัวเหลือ 0 ภายใน 9 วัน และเกิดเฉพาะเขตที่น้ำท่วมจริงช่วงนั้น ซึ่งตรงกับลักษณะน้ำค่อยๆ ลด ไม่ใช่อุปกรณ์เสีย

### กติกาฝน

| กติกา / flag | เงื่อนไข | ระดับ | ผลใน trusted |
|---|---|---|---|
| `hours_covered` | ได้อย่างน้อย 20 จาก 24 ชั่วโมง | FAIL | – |
| `unique_station_hour`, `rain_non_negative`, `hour_inside_day` | ไม่ซ้ำ, ค่า >= 0 หรือ null, ชั่วโมงอยู่ในวันนั้น | FAIL | – |
| `DUPLICATE_SITE` | ชื่อและพิกัดเดียวกันแต่ 2 รหัส (สนน กทม. กับ กทม. เช่น `528793` กับ `bma:RF.BKA.02` พบ 125 คู่ในข้อมูลปลาย พ.ย.) เก็บตัวที่ `measured_at` ใหม่กว่า | WARN | ตัวที่ซ้ำ `usable = false` |
| `STALE_RAIN` | `measured_at` เก่ากว่าชั่วโมงที่ขอเกิน 3 ชม. | WARN | `usable = false` |
| `FUTURE_READING` | `measured_at` ช้ากว่าชั่วโมงที่ขอเกิน 15 นาที (นาฬิกาสถานีผิด) WARN ไม่ใช่ FAIL เพื่อไม่ให้สถานีเดียวทำให้ทั้งวันโดน quarantine | WARN | `usable = false` |
| `ONLINE_NO_VALUE` | `online = true` แต่ `r1h` เป็น null | WARN | null คงเป็น null |
| `INCONSISTENT_ACCUMULATION` | `r1h > r3h` หรือ `r3h > r24h` เกิน 0.5 มม. | WARN | flag |

flag ของฝนผูกกับ `<code>@<ชั่วโมง>` เพราะ 1 batch มี 24 ชั่วโมง สถานีหนึ่งอาจซ้ำหรือค่าเก่าเฉพาะบางชั่วโมง

### ตัวอย่างผล (fixtures ตัดจากข้อมูลจริง)

```bash
python -X utf8 scripts/run_pipeline_local.py --popnix-from tests/fixtures/popnix
```

| batch | ผล | แถวใน trusted | สิ่งที่จับได้ |
|---|---|---|---|
| roads 2026-10-03 (11 sensor) | WARN | 1,296 (9 sensor x 144) | FL.WTL.08 ค้าง, FL.SLG.01 ค่าเพี้ยน, FL.LKB.10 20 ซม. ทั้งวัน, TN.BKA.01 และ FL.BKP.02 ไม่มี frames |
| rain 2026-10-01 14:00 (10 สถานี) | WARN | 10 | 575572 ค่าเก่า 6 ชม., 2072 และ 3711 ออนไลน์แต่ไม่มีค่า |
| rain 2026-11-28 16:00 (7 สถานี) | WARN | 7 | สถานีซ้ำ 2 คู่, 1129393 ออฟไลน์ ค่าล่าสุด 13 พ.ย. |

รันซ้ำทุก batch ได้ `Skipped` (มี `_SUCCESS.json` แล้ว)

ชื่อและพิกัด sensor ถนนไม่ได้ซ้ำในทุกแถวของ trusted ให้ join กับ `reference/popnix_sensor_khwaeng.csv` (#23)

## ทดสอบ

```bash
python -X utf8 -m unittest tests.test_validation -v     # 48 tests, ไม่ต้องใช้ AWS
python -X utf8 -m unittest tests.test_validation_popnix -v   # 42 tests POPNIX (#22)
python -X utf8 -m unittest discover -s tests             # ทั้ง repo
```

## Deploy (ผ่าน template.yaml ของ #11 v2)

ใส่ resource ข้างล่างใน `template.yaml` หลัง PR Phase 1 ของ #11 merge แล้ว ใช้ parameter / condition ตามสเปก v2 ของ #11:
`ExistingRoleName`, `EnableStateMachine`, `CreateDataBucket`, `DataBucketName` และ condition `UseExistingRole`, `CreateCustomRoles`, `ShouldCreateDataBucket`, `HasStateMachineDefinition`

ต้องเพิ่ม condition นี้ 1 ตัว:

```yaml
Conditions:
  CreatePipelineRoles: !And [!Condition CreateCustomRoles, !Condition HasStateMachineDefinition]
```

Resources:

```yaml
  PipelineStepFunction:
    Type: AWS::Serverless::Function
    Condition: HasStateMachineDefinition
    Properties:
      FunctionName: !Sub tuamyang-${Stage}-pipeline-step
      Handler: src.validation.pipeline.lambda_handler
      CodeUri: .aws-sam/stage/thaiwater/          # src/ config/ reference/ ชุดเดียวกับ ingest_thaiwater
      Runtime: python3.12
      Timeout: 120
      MemorySize: 512                              # Traffy 1 วัน ~6 MB JSON
      Environment:
        Variables:
          STORAGE_BACKEND: s3
          S3_BUCKET_NAME: !If [ShouldCreateDataBucket, !Ref DataBucket, !Ref DataBucketName]
      Role: !If
        - UseExistingRole
        - !Sub "arn:aws:iam::${AWS::AccountId}:role/${ExistingRoleName}"
        - !GetAtt PipelineStepFunctionRole.Arn

  PipelineStepFunctionLogGroup:
    Type: AWS::Logs::LogGroup
    Condition: HasStateMachineDefinition
    Properties:
      LogGroupName: !Sub /aws/lambda/tuamyang-${Stage}-pipeline-step
      RetentionInDays: 30

  PipelineStateMachine:
    Type: AWS::Serverless::StateMachine
    Condition: HasStateMachineDefinition
    Properties:
      Name: !Sub tuamyang-${Stage}-pipeline
      Type: STANDARD
      DefinitionUri: statemachine/pipeline.asl.json
      DefinitionSubstitutions:
        PipelineFunctionArn: !GetAtt PipelineStepFunction.Arn
      Role: !If
        - UseExistingRole
        - !Sub "arn:aws:iam::${AWS::AccountId}:role/${ExistingRoleName}"
        - !GetAtt PipelineStateMachineRole.Arn
      # ไม่ใช้ Events: ของ SAM เพราะจะสร้าง IAM role ให้ rule เอง (พังบน Learner Lab, D6)

  PipelineIncomingRule:
    Type: AWS::Events::Rule
    Condition: HasStateMachineDefinition
    Properties:
      Name: !Sub tuamyang-${Stage}-pipeline-incoming
      Description: Start the batch pipeline for every new object under incoming/
      EventPattern:
        source: [aws.s3]
        detail-type: [Object Created]
        detail:
          bucket:
            name: [!If [ShouldCreateDataBucket, !Ref DataBucket, !Ref DataBucketName]]
          object:
            key: [{prefix: incoming/}]
      Targets:
        - Id: tuamyang-pipeline
          Arn: !Ref PipelineStateMachine           # Ref ของ state machine = ARN
          RoleArn: !If
            - UseExistingRole
            - !Sub "arn:aws:iam::${AWS::AccountId}:role/${ExistingRoleName}"
            - !GetAtt StateMachineEventBridgeRole.Arn

  # --- role ของ prod เท่านั้น (dev ใช้ LabRole) ไม่ตั้ง RoleName เพื่อใช้แค่ CAPABILITY_IAM ---
  PipelineStepFunctionRole:
    Type: AWS::IAM::Role
    Condition: CreatePipelineRoles
    Properties:
      AssumeRolePolicyDocument:
        Version: "2012-10-17"
        Statement:
          - Effect: Allow
            Principal: {Service: lambda.amazonaws.com}
            Action: sts:AssumeRole
      ManagedPolicyArns:
        - arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole
      Policies:
        - PolicyName: pipeline-s3
          PolicyDocument:
            Version: "2012-10-17"
            Statement:
              - Effect: Allow
                Action: s3:ListBucket                # ให้ HeadObject ตอบ 404 แทน 403
                Resource: !Sub ["arn:aws:s3:::${Bucket}", {Bucket: !If [ShouldCreateDataBucket, !Ref DataBucket, !Ref DataBucketName]}]
              - Effect: Allow
                Action: s3:GetObject
                Resource:
                  - !Sub ["arn:aws:s3:::${Bucket}/incoming/*", {Bucket: !If [ShouldCreateDataBucket, !Ref DataBucket, !Ref DataBucketName]}]
                  - !Sub ["arn:aws:s3:::${Bucket}/checkpoints/*", {Bucket: !If [ShouldCreateDataBucket, !Ref DataBucket, !Ref DataBucketName]}]
                  - !Sub ["arn:aws:s3:::${Bucket}/processed/*", {Bucket: !If [ShouldCreateDataBucket, !Ref DataBucket, !Ref DataBucketName]}]
                  - !Sub ["arn:aws:s3:::${Bucket}/trusted/*", {Bucket: !If [ShouldCreateDataBucket, !Ref DataBucket, !Ref DataBucketName]}]
              - Effect: Allow
                Action: s3:PutObject
                Resource:
                  - !Sub ["arn:aws:s3:::${Bucket}/processed/*", {Bucket: !If [ShouldCreateDataBucket, !Ref DataBucket, !Ref DataBucketName]}]
                  - !Sub ["arn:aws:s3:::${Bucket}/trusted/*", {Bucket: !If [ShouldCreateDataBucket, !Ref DataBucket, !Ref DataBucketName]}]
                  - !Sub ["arn:aws:s3:::${Bucket}/quarantine/*", {Bucket: !If [ShouldCreateDataBucket, !Ref DataBucket, !Ref DataBucketName]}]

  PipelineStateMachineRole:
    Type: AWS::IAM::Role
    Condition: CreatePipelineRoles
    Properties:
      AssumeRolePolicyDocument:
        Version: "2012-10-17"
        Statement:
          - Effect: Allow
            Principal: {Service: states.amazonaws.com}
            Action: sts:AssumeRole
      Policies:
        - PolicyName: invoke-pipeline-step
          PolicyDocument:
            Version: "2012-10-17"
            Statement:
              - Effect: Allow
                Action: lambda:InvokeFunction
                Resource:
                  - !GetAtt PipelineStepFunction.Arn
                  - !Sub "${PipelineStepFunction.Arn}:*"

  StateMachineEventBridgeRole:
    Type: AWS::IAM::Role
    Condition: CreatePipelineRoles
    Properties:
      AssumeRolePolicyDocument:
        Version: "2012-10-17"
        Statement:
          - Effect: Allow
            Principal: {Service: events.amazonaws.com}
            Action: sts:AssumeRole
      Policies:
        - PolicyName: start-pipeline
          PolicyDocument:
            Version: "2012-10-17"
            Statement:
              - Effect: Allow
                Action: states:StartExecution
                Resource: !Ref PipelineStateMachine
```

ตรวจด้วย `cfn-lint` 1.60 ใน template จำลองที่มี parameter/condition ตาม v2 แล้ว เหลือคำเตือน W1031 1 ข้อ: ถ้า `CreateDataBucket=false` และ `DataBucketName=""` ARN ของ bucket จะว่าง กรณีนี้ไม่เกิดตาม `samconfig.toml` ของ v2 (prod สร้าง bucket, dev ระบุชื่อ bucket)

หมายเหตุ:
- ทุก resource ปิดด้วย `HasStateMachineDefinition` เปิดด้วย `EnableStateMachine=true` ใน `parameter_overrides`
- Role ทั้ง 3 จุด (Lambda, state machine, EventBridge rule) ใช้ `ExistingRoleName` ตาม D6 ของ #11 ใน dev ใช้ LabRole ได้ทั้งหมด ไม่มี resource ไหนที่ SAM สร้าง IAM role ให้เอง
- เช็กใน Learner Lab ก่อน deploy dev ว่า LabRole ให้ `states.amazonaws.com` และ `events.amazonaws.com` assume ได้:
  `aws iam get-role --role-name LabRole --query "Role.AssumeRolePolicyDocument.Statement[].Principal.Service" --output json`
- bucket ต้องเปิด EventBridge notification ใน prod template ทำให้ (D7) ส่วน bucket ใน dev ที่สร้างด้วย `aws s3 mb` ต้องเปิดเองครั้งเดียว:
  `aws s3api put-bucket-notification-configuration --bucket <ชื่อ bucket> --notification-configuration '{"EventBridgeConfiguration": {}}'`
  (คำสั่งนี้แทนที่ notification config เดิมทั้งหมดของ bucket)
- Rule ไม่ต้องกรองไฟล์ marker: ThaiWater เขียน 1 ไฟล์ต่อ batch, Traffy เขียน 1 ไฟล์ต่อรอบ, ไฟล์อื่นใต้ `incoming/` CheckBatch ข้ามให้เอง
- `TuamYangCfnExecutionRole` ต้องมีสิทธิ์ `states:*`, `events:*Rule`/`events:*Targets`, `iam:*Role*` และ `iam:PassRole` บน `tuamyang-*` (ใส่ใน bootstrap รอบแรกแล้วตาม v2)
- ค่าใช้จ่าย: waterlevel ทุก 15 นาที + ฝนทุกชั่วโมง ≈ 3,600 execution/เดือน × ~6 transition ≈ 22,000 transition เกิน free 4,000 ของ Standard workflow ราว $0.45/เดือน (หักจากเครดิต Free plan)
- ตรวจ ASL กับ AWS ได้ใน Learner Lab: `aws stepfunctions validate-state-machine-definition --definition file://statemachine/pipeline.asl.json` (ต้องแทน `${PipelineFunctionArn}` ก่อน)

## ยังเหลือ

- [ ] deploy ใน Learner Lab ของตัวเองแล้วเก็บหลักฐานจาก S3 จริง (execution graph, `_SUCCESS.json`, ไฟล์ใน `quarantine/`)
- [ ] ใส่ resource ข้างบนใน `template.yaml` หลัง #11 Phase 1 merge และตั้ง `EnableStateMachine=true`
- [ ] ตกลงกับ #2 เรื่อง schema ของ `trusted/` (คอลัมน์ใน JSONL) สำหรับ Glue table
