# Báo cáo cá nhân · Day26 Release gate — HoangQuocAnh-2A202603707

> Mọi nhận định dưới đây dẫn số liệu từ report JSON trong `submission/reports/`, log trong `submission/evidence/`, `release/registry.json` và `release/audit_log.jsonl`. Toàn bộ chuỗi lệnh được chạy bằng `scratch/run_lab.ps1` (log từng bước ở `submission/evidence/*.txt`).
>
> Mọi lần chạy làm bằng chứng đều **có trace** trên Langfuse Cloud (region JP, `user_id = 2A202603707`). Report có `"traced": true`, và trace id trong báo cáo là `trace_id` trong các report JSON. Các trace đã được kiểm tra lại qua Langfuse API, kết quả ở `submission/evidence/cp1-langfuse-verify.txt` và `submission/evidence/langfuse-traces-by-version.txt`. Ảnh chụp Langfuse và GitHub nằm ở `submission/evidence/*.jpg`; link PR ở mục 5 và 6.

## 1. Thông tin

- Họ tên: Hoàng Quốc Anh
- MSSV (trùng `student.yaml`): 2A202603707
- Email: 26ai.anhhq@vinuni.edu.vn
- Link repository: https://github.com/QuocAnhtapcode/K5-Track2-DAY26-HoangQuocAnh-2A202603707-LLMOps-AgentOps-Release-Observability
- Dataset version (in ra khi chạy `eval`): `ds-8698bc87ec` (main, 20 ticket: T001, T004, T007, T008, T009, T011, T013, T018, T023, T030, T031, T033, T036, T037, T043, T045, T046, T049, T052, T054, trong đó có 9 ticket cần `lookup_order`); peak: `ds-75ddc28925`
- Hệ điều hành / Python: Windows 11 Home / Python 3.13.4 (venv), google-adk 2.16.1, langfuse 4.18.0, litellm 1.113.3 (CP1)
- LLM cho CP1: **OpenAI `gpt-4.1-mini`** qua LiteLLM, thay cho Gemini (lý do ở mục 8). CP2–CP5 dùng mock LLM của lab.

## 2. CP1 — Trace agent ADK

Code: `src/part1_adk_tracing.py` (TODO 2–7).

| TODO | Cách làm |
|---|---|
| 2 | `GoogleADKInstrumentor().instrument()`: mọi agent run, LLM call và tool call của ADK thành span OTel, và Langfuse nhận các span đó qua OTLP |
| 3 | `instruction` yêu cầu agent **luôn** gọi `say_hello` trước rồi chào bằng đúng chuỗi tool trả về; `tools=[say_hello]` |
| 4 | `propagate_attributes(trace_name="hello-agent-request", tags=["google-adk", "cookbook"], metadata={"example": "named-trace"})` |
| 5 | `researcher.output_key="research_facts"` ghi output vào `session.state`; `writer.instruction` chứa `{research_facts}` để ADK chèn state vào; `Workflow(edges=[("START", researcher, writer)])` chạy tuần tự |
| 6 | `Langfuse.create_trace_id()` tạo trước một trace id W3C (32 hex). Span `adk-request` dùng nó qua `trace_context={"trace_id": ...}` |
| 7 | `langfuse.create_score(trace_id=predefined_trace_id, name="user-feedback", value=1, data_type="NUMERIC", comment="The answer was helpful.")` |

Ngoài TODO 2–7, tôi thêm hàm `build_llm()`. Khi có `OPENAI_API_KEY` thì các agent dùng `LiteLlm(model="openai/<OPENAI_MODEL>")`, không có thì quay về Gemini như đề gốc. `main()` chỉ bắt buộc một trong hai key LLM. Lần chạy ngày 2026-12-12, khoảng 10:53–10:54 UTC (`submission/evidence/cp1-run.txt`), đi hết 4 ví dụ và in `Scored trace_id: 6cf43762a831cc30248bd2dabaf79a56`. Ở Example 3, `writer` tóm tắt đúng 2 ý mà `researcher` đã ghi vào `session.state["research_facts"]`.

| Example | Trace id | Bằng chứng trên Langfuse (`cp1-langfuse-verify.txt`) | Ảnh |
|---|---|---|---|
| 1. Agent + tool | `df1aa02891c53f1b91c949e5a16651ae` | `invocation [hello_app]` → `agent_run [hello_agent]` → `call_llm` (84/11 token) → **TOOL `say_hello`** → `call_llm` (116/7) | [`cp1-trace-example1.jpg`](../../submission/evidence/cp1-trace-example1.jpg) |
| 2. Trace có tên | `58975a3ea97b2736cf3b9ebaa7811b99` | traceName **`hello-agent-request`**, tags **`['google-adk', 'cookbook']`**, metadata **`example = named-trace`** | [`cp1-trace-named.jpg`](../../submission/evidence/cp1-trace-named.jpg), [`cp1-traces-list.jpg`](../../submission/evidence/cp1-traces-list.jpg) |
| 3. Pipeline | `a29719e53c77e2a5b939bb905f520848` | traceName `research-pipeline`; `invoke_workflow research_pipeline` → **`agent_run [researcher]`** (30/42 token) → **`agent_run [writer]`** (103/36 token) | [`cp1-trace-pipeline.jpg`](../../submission/evidence/cp1-trace-pipeline.jpg) |
| 4. Score | `6cf43762a831cc30248bd2dabaf79a56` | span gốc **`adk-request`**; score **`user-feedback = 1.0`, NUMERIC, comment "The answer was helpful."**, `subject = {kind: trace, id: 6cf43762…}` | [`cp1-trace-score.jpg`](../../submission/evidence/cp1-trace-score.jpg) |

**Vì sao Example 2 phải dùng `run_async()`:** `propagate_attributes(...)` không ghi trực tiếp vào span nào. Nó đặt trace name, tags và metadata vào **OTel context**, mà context này dựa trên `contextvars`, gắn với luồng thực thi hiện tại. Chỉ span nào **bắt đầu bên trong context đó** mới mang các attribute này. `runner.run_async()` chạy agent ngay trong event loop và task của khối `with`, nên span gốc của invocation cùng mọi span con (LLM, tool) nằm trong context đang có attribute. `runner.run()` là wrapper đồng bộ: nó tạo một **thread nền** và gọi `asyncio.run(...)` với một event loop mới. Thread mới khởi động với `contextvars` rỗng, nên ở các bản ADK cũ (bản cookbook dùng) attribute không vào span và trace rơi về tên mặc định. Tôi đọc mã `google/adk/runners.py` của bản 2.16.1 đang cài: `Runner.run()` nay đã bọc thread bằng `contextvars.copy_context().run`. Nhưng đó vẫn chỉ là **bản sao chụp lúc khởi động**, chạy ở thread và event loop khác. `run_async()` là cách duy nhất bảo đảm span nằm đúng trong context của khối `with`, và cũng không chặn event loop (script đang ở trong `async def`). Đối chiếu trên trace của tôi: Example 1 (`df1aa028…`, chạy `run()` ngoài `with`) giữ tên mặc định `invocation [hello_app]`, `tags=[]`, không có metadata `example`. Example 2 (`58975a3e…`, `run_async()` trong `with`) có cùng cây span (agent → LLM → tool `say_hello` → LLM) nhưng mang tên `hello-agent-request`, 2 tag và `example=named-trace`. Như vậy attribute đi theo context của khối `with` xuống tận các span con. Ảnh [`cp1-traces-list.jpg`](../../submission/evidence/cp1-traces-list.jpg) cho thấy cột Trace Name của 4 trace CP1: chỉ Example 1 giữ tên mặc định `invocation [hello_app]`.

## 3. CP2 — Release unit và baseline

- **Digest của v1:** `sha256:417e8368e80dc27a` (`status`: `production -> v1 sha256:417e8368e80dc27a`, log `submission/evidence/cp2-init-eval-v1.txt`).
- **Trường nằm trong digest:** `model`, `params` (temperature, max_tokens), `prompt`, `tools` (tool schema). Đây là những gì quyết định hành vi: đổi bất kỳ trường nào thì output đổi, nên digest phải đổi theo. `compute_digest` chỉ lấy các trường đó, serialize thành JSON chuẩn hóa (`sort_keys=True` ở mọi cấp lồng nhau, `separators=(",", ":")`, `ensure_ascii=False`), băm SHA-256 rồi lấy 16 hex đầu. **Không nằm trong digest:** `name`, `description`, `commit_message`, vì đây là mô tả và không đổi hành vi. Nếu chúng nằm trong digest thì sửa một lỗi chính tả trong mô tả cũng sinh "version mới", và hai bundle chạy y hệt nhau lại bị coi là khác nhau. Thứ tự phần tử trong list (ví dụ `tools`) vẫn được giữ, vì đó là một phần nội dung. Digest cũng không phụ thuộc kiểu xuống dòng: file v1 trên Windows (CRLF) và bản trong git (LF) cho cùng `sha256:417e8368e80dc27a`, nên CI trên Linux khớp registry.
- **Metric baseline v1** (`submission/reports/eval-v1-417e8368.json`, `eval --label production`):

| score | category | priority | escalate | json_valid | tool_error | p95 | cost/item |
|---|---|---|---|---|---|---|---|
| 71.7% | 85.0% | 80.0% | **50.0%** | 95.0% | 0.0% | 1052 ms | $0.000065 |

- **Field yếu nhất: `escalate` (50%, sai 10/20 ticket).** Lỗi đi theo cả hai chiều, cho thấy model đoán chứ không theo luật nào:
  - escalate thừa (gold `false`, output `true`): T001, T004, T008, T023, T036, T054
  - escalate thiếu (gold `true`, output `false`): T030, T033, T046, T049 (T049 là JSON hỏng)
  - Trace minh họa 1: **T001**: "chờ đơn LX730226 quá hạn 2 ngày" (gold `giao_tre/P2/escalate=false`), output `{"category": "giao_tre", "priority": "P2", "escalate": true, ...}`. Đúng category và priority nhưng vẫn chuyển cấp một ca P2 bình thường. Trace id **`40db0a53f564828ff8c8345d14efec2c`** (version `v1-417e8368`, score `field_accuracy = 0.667`, `json_valid = 1`, có span tool `lookup_order` OK)
  - Trace minh họa 2: **T030**: hàng hỏng giá trị cao (gold `hang_hong/P1/escalate=true`), output `{"category": "hang_hong", "priority": "P1", "escalate": false, ...}`. Model đã nhận ra là P1 mà vẫn không chuyển cấp. Trace id **`51e7d78a9f1f3a6315ab8a0d419465b2`** (version `v1-417e8368`, `field_accuracy = 0.667`)
  - Nguyên nhân trong bundle: prompt v1 chỉ có dòng "escalate là true hoặc false", không có điều kiện **khi nào** escalate. Priority cũng chỉ có "P1, P2 hoặc P3" mà không có luật (priority 80%, sai T007, T033, T049, T052). Dữ liệu gold cho thấy `escalate = true` ⇔ `priority = P1` (18/18 ticket P1 escalate, 42/42 ticket P2/P3 không escalate).
  - Lọc Langfuse theo version `v1-417e8368` ra **70 trace**: 30 trace `triage:eval-main` (20 trace baseline CP2 và 10 trace của lần `--limit 10` ở CP3) cộng 40 trace `triage:baseline` (v1 làm baseline trong 2 lần release ở CP4). Trace mang tag `logix-mini` và metadata `bundle_digest = sha256:417e8368e80dc27a`. Ví dụ trace T001 có `run_id = eval-main-b980c497`, khớp `run_id` trong `eval-v1-417e8368.json`, nên nối trace về đúng report và đúng bundle được (`langfuse-traces-by-version.txt`). Ảnh: [`cp2-langfuse-filter-v1.jpg`](../../submission/evidence/cp2-langfuse-filter-v1.jpg) (bộ lọc `version:v1-417e8368`, Total ≈ 70), cùng 2 trace minh họa [`cp2-trace-T001-v1.jpg`](../../submission/evidence/cp2-trace-T001-v1.jpg) và [`cp2-trace-T030-v1.jpg`](../../submission/evidence/cp2-trace-T030-v1.jpg).
  - Registry cũng được mirror sang Langfuse Prompt Management (prompt `logix-ops-triage`, `langfuse_version` 1/2/3 trong `registry.json`), và nhãn `production` trên Langfuse dời theo mỗi lần promote/rollback.
- **Sửa `v1.yaml` sau khi đăng ký** (`submission/evidence/cp2-immutability.txt`): đổi `temperature: 0.2 → 0.25` rồi chạy `eval --label production`. CLI từ chối (exit 1): *"File release/bundles/v1.yaml đã bị sửa sau khi đăng ký: digest sha256:b9d040fae771cd5d khác sha256:417e8368e80dc27a trong registry. Version là bất biến…"*. Sau khi hoàn tác, `status` trở lại `v1 sha256:417e8368e80dc27a`. Như vậy là đúng: registry hứa rằng "v1" là **đúng một nội dung**. Nếu cho sửa tại chỗ thì nhãn `production -> v1` nói dối (đang chạy thứ khác thứ đã qua gate), report baseline cũ không còn đối chiếu được, và rollback "về v1" sẽ khôi phục một bản chưa ai đánh giá. Thay đổi phải đi qua một version mới. Version là bất biến; thứ di động là **nhãn** `production`.

## 4. CP3 — Eval gate

Cài `decide` trong `src/lab/gate.py`: (1) gom **mọi** thiếu sót về bằng chứng của cả baseline và candidate (thiếu metric hoặc None/NaN, `n < min_samples`, `judge_coverage < min_judge_coverage`, baseline p95/cost ≤ 0). Có thiếu sót thì trả INCONCLUSIVE, ưu tiên hơn FAIL, `checks=[]`, `reasons` liệt kê từng thiếu sót. (2) Đủ bằng chứng thì tính **đủ cả 5 check** bằng `check()`. (3) Có check hỏng thì FAIL, mỗi check hỏng một dòng lý do; không thì PASS.

- **Lần INCONCLUSIVE** (`submission/evidence/cp3-gate-inconclusive.txt`, `submission/reports/gate-cp3-inconclusive.json`):
  `eval --bundle release/bundles/v1.yaml --limit 10 --out submission/reports/eval-v1-limit10.json`, rồi `gate --baseline submission/reports/eval-v1-417e8368.json --candidate submission/reports/eval-v1-limit10.json` cho ra **INCONCLUSIVE** (exit 2), lý do `candidate: n=10 < min_samples=15`. Đáng chú ý: 10 ticket đầu cho score **73.3%** (cao hơn baseline 71.7%) và json_valid 100%. Nếu chỉ nhìn điểm thì nó "đạt", nhưng 10 mẫu chưa đủ để kết luận.
- **Lần thử với bundle `scratch/`** (`submission/evidence/cp3-gate-scratch.txt`, `submission/reports/gate-cp3-temp07.json`): `scratch/v1-temp07.yaml` là bản sao v1 chỉ đổi `temperature 0.2 → 0.7` (`diff`: chỉ `params` khác; digest `sha256:6def21dee4a79b1e`). `eval --bundle scratch/v1-temp07.yaml` rồi `gate` cho ra **FAIL** (exit 1):

| check | giá trị | ngưỡng | kết quả |
|---|---|---|---|
| json_valid_rate | 0.9500 | ≥ 0.95 | OK |
| tool_error_rate | 0.0000 | ≤ 0.05 | OK |
| **score_drop** | **0.0333** | ≤ 0.02 | **X** |
| p95_latency_ratio | 1.0000 | ≤ 1.3 | OK |
| cost_ratio | 1.0000 | ≤ 2.0 | OK |

  Score tụt 71.7% → 68.3% (priority 80% → 75%, escalate 50% → 45%) vì temperature cao làm model sai nhiều hơn. Cost và latency không đổi, JSON vẫn hợp lệ. Đây đúng là ca "tụt vài điểm nhưng mọi ngưỡng tuyệt đối vẫn đạt": chỉ `score_drop` bắt được.
  Đối chứng thêm `scratch/v1-temp04.yaml` (temperature 0.4, `cp3-gate-scratch-temp04.txt`): score 70.0%, `score_drop = 0.0167 ≤ 0.02` nên **PASS**. Mức tụt 1.7 điểm (dưới 1 ticket trong 20 ticket × 3 field) nằm trong dung sai policy.
- **INCONCLUSIVE khác FAIL thế nào, vì sao không được coi là PASS:** FAIL nghĩa là *đã đủ bằng chứng và bằng chứng cho thấy candidate tệ hơn*. INCONCLUSIVE nghĩa là *chưa đủ bằng chứng để nói gì*: ít mẫu, judge chấm chưa đủ, thiếu metric. Lần `--limit 10` ở trên cho thấy rủi ro: điểm 73.3% trông tốt hơn baseline, nhưng trên 10 ticket mỗi ticket sai là ~3.3 điểm, nên con số này chủ yếu là nhiễu. Coi INCONCLUSIVE là PASS thì ai cũng lách gate được bằng cách chạy ít mẫu hoặc để judge timeout. Coi nó là FAIL thì lại đổ lỗi cho candidate một cách oan uổng. Hành động đúng là **pause**: không đụng production, bổ sung bằng chứng rồi chạy lại (CP4 dùng đúng luồng này). Cả hai đều chặn merge trong CI (exit 1 và 2).
- **Vì sao `score_drop` so với baseline:** ngưỡng tuyệt đối (ví dụ score ≥ 60%) chỉ hỏi "có đủ tệ để xấu hổ không", nên không thấy được regression nhỏ khi baseline đang cao hơn ngưỡng nhiều. Với v1-temp07, score 68.3% vẫn vượt mọi ngưỡng tuyệt đối hợp lý nhưng kém production 3.3 điểm. Câu hỏi của release là "bản mới có làm production **tệ hơn hiện tại** không", nên mốc so sánh phải là version đang giữ nhãn `production`, chạy **trên cùng bộ ticket**. Cách này còn tự nâng chuẩn: khi production lên v2 (88.3%), candidate sau phải bám mức 88.3% chứ không phải một ngưỡng cố định đã lỗi thời.

## 5. CP4 — Candidate và phát hành

Cài `decide_and_record` trong `src/lab/release.py`. Kiểm override **trước** mọi tác động: tên phải nằm trong `allowed_overrides`, `reason` và `ticket` phải là chuỗi không rỗng sau khi strip. Sai thì `ValueError`, không register, không dời nhãn, không ghi audit. Sau đó luôn `register` candidate. PASS thì `promoted`. Không PASS nhưng có override hợp lệ thì `override-promoted`. FAIL thì `blocked`. INCONCLUSIVE thì `paused`. Cuối cùng ghi **một** dòng audit đủ 15 trường, `production_version_after` đọc lại từ registry sau khi xử lý.

- **Sửa gì trong `v2.yaml`, nhắm vào điểm yếu nào ở CP2:** chỉ sửa **prompt**, giữ nguyên `model: logix-mini`, `temperature 0.2`, `max_tokens 256` và tool schema để quy được hiệu quả về đúng thay đổi. Cụ thể:
  1. **Luật escalate** (điểm yếu số 1): "đặt escalate = true khi và chỉ khi priority là P1; mọi trường hợp khác escalate = false", rút ra từ quan sát gold (escalate ⇔ P1).
  2. **Luật P1/P2/P3** (điểm yếu số 2, và vì escalate phụ thuộc priority): P1 = khách VIP có hàng hỏng hoặc trễ ≥ 5 ngày, hàng hỏng ≥ 4.500.000 đ, trễ ≥ 6 ngày, hoặc dọa báo chí/luật sư. P2 = sự cố thật chưa tới P1. P3 = câu hỏi chung hoặc trễ 1 ngày.
  3. **Một ví dụ** đầu ra P1/escalate=true.
  Digest v2: `sha256:ef052d9e795be867`.
- **Metric v1 → v2** (`ci` trong `cp4-ci-v2.txt`; `submission/reports/eval-v2-ef052d9e.json`):

| Metric | v1 | v2 | Δ |
|---|---|---|---|
| score | 71.7% | **88.3%** | +16.7 điểm |
| category / priority / escalate | 85.0% / 80.0% / **50.0%** | 90.0% / 90.0% / **85.0%** | +5 / +10 / **+35** điểm |
| json_valid / tool_error | 95.0% / 0.0% | 95.0% / 0.0% | 0 |
| p95 latency | 1052 ms | 1118 ms | +6.3% (ratio 1.0631) |
| cost / item | $0.000065 | $0.000090 | +38.5% (ratio 1.3846) |

  Theo từng ticket: luật escalate sửa đúng 7/10 ca sai của v1 (T001, T004, T030, T033, T036, T046, T054). Luật priority sửa T033 (P3 → P1) và T052 (P3 → P2). Category của T023 cũng được sửa (hang_hong → sai_dia_chi). Còn sai: T008 và T023 (vẫn escalate thừa), T007 (P1 bị đoán P2), T018 (category giao_tre bị đoán sai_dia_chi), T049 (JSON hỏng, cả 3 field).
- **Đánh đổi cost/latency so với giới hạn policy:** prompt dài hơn (393 → 891 ký tự) nên token input tăng. Cost/item +38.5% (ratio **1.38**, giới hạn **2.0**, còn ~31% headroom), p95 +6.3% (ratio **1.06**, giới hạn **1.3**). Đổi lại +16.7 điểm score và +35 điểm escalate. Tôi cân nhắc biến thể "chỉ thêm luật escalate": cost ratio chỉ 1.03 nhưng score 83.3%, priority không cải thiện. Biến thể "luật + không ví dụ" cho 86.7% với cost ratio 1.29. Tôi chọn bản có ví dụ vì +1.6 điểm score (category 85% → 90%) mà vẫn còn xa giới hạn cost. json_valid đứng đúng ngưỡng 0.95 ở cả v1 và v2 (T049 hỏng JSON): đây là rủi ro còn lại, không phải do v2 gây ra.
- **Release `paused` và `promoted`** (`release/audit_log.jsonl`):
  - `release --candidate release/bundles/v2.yaml --judge-timeout 0.3` cho ra **PAUSED**, release **`rel-a5f60bc725`**. Gate INCONCLUSIVE vì `judge_coverage = 0.75 < 0.9` ở cả baseline và candidate (judge chấm 15/20). Production vẫn là v1, v2 được đăng ký thành version 2. Evidence: `submission/reports/rel-a5f60bc725-{baseline,candidate,gate}.json`, log `cp4-release-paused.txt`.
  - `release --candidate release/bundles/v2.yaml` cho ra **PROMOTED**, release **`rel-35814527a8`**. Gate PASS cả 5 check, production v1 → v2. Evidence: `submission/reports/rel-35814527a8-{baseline,candidate,gate}.json`, log `cp4-release-promoted.txt`. `status`: `production -> v2 sha256:ef052d9e795be867`.
- **Link PR có check `eval-gate` xanh:** [PR #1](https://github.com/QuocAnhtapcode/K5-Track2-DAY26-HoangQuocAnh-2A202603707-LLMOps-AgentOps-Release-Observability/pull/1) (`cp4-v2` → `main`, đã merge). Check `eval-gate / gate` **passed**; log CI chạy `ci --candidate release/bundles/v2.yaml` cho baseline v1 `sha256:417e8368e80dc27a` → candidate v2 `sha256:ef052d9e795be867`: **PASS** (score_drop −0.1667, p95 ratio 1.0631, cost ratio 1.3846). Ảnh [`cp4-pr-green.jpg`](../../submission/evidence/cp4-pr-green.jpg) và log [`cp4-pr-green-log.jpg`](../../submission/evidence/cp4-pr-green-log.jpg) ([run](https://github.com/QuocAnhtapcode/K5-Track2-DAY26-HoangQuocAnh-2A202603707-LLMOps-AgentOps-Release-Observability/actions/runs/48994928119)). Nhánh PR mang `registry.json` ở trạng thái CP2 (production = v1, sinh bằng `init`), đúng thứ tự CHECKPOINTS, để CI so v1 với v2.
- **So sánh trace v1 và v2 trên cùng ticket** (`langfuse-traces-by-version.txt`; ảnh v1 [`cp2-trace-T001-v1.jpg`](../../submission/evidence/cp2-trace-T001-v1.jpg), [`cp2-trace-T030-v1.jpg`](../../submission/evidence/cp2-trace-T030-v1.jpg) và v2 [`cp4-trace-T001-v2.jpg`](../../submission/evidence/cp4-trace-T001-v2.jpg), [`cp4-trace-T030-v2.jpg`](../../submission/evidence/cp4-trace-T030-v2.jpg)):

| Ticket | v1 (`v1-417e8368`) | v2 (`v2-ef052d9e`) |
|---|---|---|
| T001 (gold P2, escalate=false) | `40db0a53f564828ff8c8345d14efec2c`: `"escalate": true`, field_accuracy 0.667, 186 token input, $0.0000645 | `65b51bea05ade88e94105331875cb88a`: `"escalate": false`, field_accuracy **1.0**, 352 token input, $0.0000894 |
| T030 (gold P1, escalate=true) | `51e7d78a9f1f3a6315ab8a0d419465b2`: `"escalate": false`, field_accuracy 0.667 | `a886b0a38382b017a34786441f68695c`: `"escalate": true`, field_accuracy **1.0** |

  Cùng một ticket, cùng model `logix-mini` và cùng params: output đổi đúng ở field `escalate`. Trace cũng cho thấy cái giá phải trả, khi token input tăng 186 → 352 do prompt dài hơn. Đây chính là nguồn gốc của cost ratio 1.38.

## 6. CP5 — Báo cáo sự cố hotfix

- **Timeline** (UTC, theo `release/audit_log.jsonl` và `registry.json › label_history`; incident **INC-2607**):

| Giờ (UTC) | Sự kiện | Release id | Production sau |
|---|---|---|---|
| 10:56:25 | v2 promoted (gate PASS) | `rel-35814527a8` | v2 |
| — | Đồng nghiệp đẩy hotfix: `make-fault` sinh `release/bundles/v3-hotfix.yaml` từ production v2, commit message *"Nâng model để tăng chất lượng phân loại"*, digest `sha256:ebe6bc078e6edcd1` | — | v2 |
| — | PR thêm `v3-hotfix.yaml`: check `eval-gate` **đỏ** (local: `ci` exit 1, `cp5-ci-v3-hotfix.txt`) | — | v2 |
| 10:56:34 | `release` cho ra **BLOCKED** (gate FAIL), v3 được đăng ký thành version 3 | `rel-b9eeb1e750` | v2 |
| 10:56:39 | Sales ép lên: `--override emergency-promotion-v1` cho ra **OVERRIDE-PROMOTED** | `rel-4088dd1fd5` | **v3** |
| sau đó | `eval --label production` quan sát production: cost/item $0.001500, p95 1976 ms (`eval-v3-hotfix-ebe6bc07.json`) | — | v3 |
| 10:56:43 | `rollback --to-version 2` cho ra **ROLLED-BACK** | `rel-78b5753b7e` | v2 |

- **Thay đổi trong hotfix** (`diff --a release/bundles/v2.yaml --b release/bundles/v3-hotfix.yaml`, `cp5-make-fault-diff.txt`): `Trường pinned khác nhau: ['model']`, `model: "logix-mini"` → `"logix-pro"`. Prompt, params và tools giữ nguyên. Commit message nói "tăng chất lượng" nhưng không nhắc đến chi phí.
- **Nguyên nhân gốc và chuỗi bằng chứng:**
  1. *Trường bị đổi:* chỉ `model` (diff ở trên), nên mọi chênh lệch metric đều do đổi model.
  2. *Biểu hiện trong trace* (`langfuse-traces-by-version.txt`). Lọc version candidate `cand-ebe6bc07` ra 40 trace `triage:candidate` (2 lần release BLOCKED/OVERRIDE), tổng cost **$0.0600**. Lọc version `v3-ebe6bc07` (production sau override) ra 20 trace, tổng cost **$0.0300**, trong khi 20 trace `eval-main` của v2 chỉ tốn khoảng $0.0018. Generation mang tag và model **`logix-pro`**, params giữ nguyên (`temperature 0.2`, `max_tokens 256`). Cost nằm ở `cost_details`, latency mô phỏng nằm ở metadata `latency_ms_simulated`:
     - **T023**: v2 1160.7 ms, $0.000089 → v3 **2018.5 ms**, **$0.001490** (×16.7 cost). Trace candidate **`798c52ee0706deb519e8df0d441ac057`** (release `rel-b9eeb1e750`), trace production **`8a26a492ffe0b9830a4ad74a4d35294c`**. Output vẫn đúng (`field_accuracy = 1.0`), tool `lookup_order` OK. Ảnh [`cp5-trace-hotfix-1.jpg`](../../submission/evidence/cp5-trace-hotfix-1.jpg) và metadata [`cp5-trace-hotfix-1-metadata.jpg`](../../submission/evidence/cp5-trace-hotfix-1-metadata.jpg) (`version cand-ebe6bc07`, `bundle_digest sha256:ebe6bc078e6edcd1`, `latency_ms_simulated 2018.5`, `run_id candidate-ab5a6435` khớp `rel-b9eeb1e750-candidate.json`)
     - **T054**: v2 1115.3 ms, $0.000091 → v3 **1975.5 ms**, **$0.001520**. Trace candidate **`90c0610bee894dc181333686ccb740ce`**, trace production **`ff0a0142ca80415f243569c50e8084cb`**. `field_accuracy = 1.0`. Ảnh [`cp5-trace-hotfix-2.jpg`](../../submission/evidence/cp5-trace-hotfix-2.jpg)
     - Ticket không cần tra cứu cũng chậm: T009 866.1 → 1720.9 ms. Vậy độ trễ đến từ chính model, không phải từ tool `lookup_order` (tool_error = 0%).
  3. *Check gate hỏng* (`submission/reports/rel-b9eeb1e750-gate.json`):

| check | giá trị | ngưỡng | |
|---|---|---|---|
| json_valid_rate | 0.95 | ≥ 0.95 | OK |
| tool_error_rate | 0.00 | ≤ 0.05 | OK |
| score_drop | −0.0500 (score **tăng** 88.3% → 93.3%) | ≤ 0.02 | OK |
| **p95_latency_ratio** | **1.7662** (1976 / 1118 ms) | ≤ 1.3 | **X** |
| **cost_ratio** | **16.6667** ($0.001500 / $0.000090) | ≤ 2.0 | **X** |

  Kết luận: hotfix **không làm tệ chất lượng** (ngược lại score +5 điểm, escalate 85% → 95%) mà gây **regression vận hành**. Chi phí mỗi ticket tăng 16.7 lần, p95 tăng 77%. Theo slide, đổi model sang `logix-pro` là một thay đổi kiến trúc về chi phí, cần duyệt ngân sách, không phải "hotfix nhỏ" lúc 23h.
- **Nếu policy chỉ có ngưỡng tuyệt đối:** lỗi này **không bị bắt**. Hai ngưỡng tuyệt đối của `gate-v1` đều đạt (json_valid 0.95 ≥ 0.95, tool_error 0.00 ≤ 0.05). Thêm một ngưỡng tuyệt đối về chất lượng (kiểu score ≥ X) cũng đạt, vì score còn tăng lên 93.3%. Chỉ hai check **tương đối so với baseline** (p95 ×1.77 > 1.3, cost ×16.7 > 2.0) mới chặn được. Nếu dùng ngưỡng tuyệt đối về cost thì phải có người đặt sẵn đúng con số. Còn tỉ lệ so với production thì tự co giãn theo mức chi phí hiện tại.
- **Override:** `--override emergency-promotion-v1 --reason "Sales yêu cầu lên ngay trong tối nay dù gate FAIL (cost/latency); chấp nhận rủi ro tạm thời, theo dõi production" --ticket INC-2607`. Audit `rel-4088dd1fd5` ghi `decision: FAIL`, `action: override-promoted` kèm nguyên dict override, nên ai override, vì sao, ticket nào đều truy được. `decide_and_record` từ chối override thiếu reason/ticket hoặc tên không nằm trong `allowed_overrides` (test `test_release_override_requires_ticket`). **Override nên được kiểm soát thế nào:** (1) chỉ qua đường override **có tên, có version** trong policy, bắt buộc reason + ticket incident (đã có); (2) người override không được là tác giả thay đổi, cần người duyệt thứ hai (on-call lead hoặc owner ngân sách) và lưu tên người duyệt trong audit; (3) override có **thời hạn**: tự tạo việc rollback/re-review sau N giờ, kèm cảnh báo cost/latency tăng cường khi production đang chạy bản FAIL; (4) đếm số lần override theo tháng như một metric. Override thường xuyên là dấu hiệu policy sai hoặc quy trình bị lách; (5) không áp dụng override cho FAIL về an toàn hoặc JSON hỏng, chỉ cho phép với check về cost/latency.
- **Rollback:** `python src/run.py rollback --to-version 2 --reason "Hotfix v3 (model logix-pro) làm cost/item và p95 latency vượt policy; quay về v2 đã qua gate" --ticket INC-2607`. Release `rel-78b5753b7e`, chạy hết **1.4 s** (`cp5-rollback.txt`, tính cả khởi động Python và dời nhãn trên Langfuse Prompt Management; bản `--no-trace` chỉ 0.14 s). Cần ba thứ: version đích có sẵn trong registry (v2, digest `sha256:ef052d9e795be867`), file bundle bất biến tương ứng, và reason + ticket. **Vì sao nhanh hơn rollback code:** rollback ở đây chỉ **dời nhãn** `production` 3 → 2 (một dòng trong `label_history`). Không build, không chạy CI, không deploy lại, không chạy lại eval, vì v2 đã được gate đánh giá (`rel-35814527a8`) và digest bảo đảm thứ khôi phục chính là thứ đã qua gate. Rollback code phải revert commit, build image, chờ pipeline và deploy, mất cỡ phút đến giờ, trong khi mỗi phút chạy v3 tốn gấp 16.7 lần chi phí.
- **Phòng ngừa:** (1) CI bắt buộc `eval-gate` là **required check** + branch protection, để PR đỏ không merge được; (2) đổi `model` thì bắt buộc gắn nhãn "cost review", có owner ngân sách duyệt và bắt buộc qua canary (B1) thay vì promote 100%; (3) thêm alert production theo version: cost/item và p95 theo `version` trên Langfuse, cảnh báo khi vượt 1.3× hoặc 2× so với version trước; (4) chặn release ngoài giờ (23h) trừ khi có incident ticket; (5) policy mới (`gate-v2`) nếu cần thì phải tăng `policy_version`, không sửa ngưỡng tại chỗ.
- **Link PR có check `eval-gate` đỏ:** [PR #2](https://github.com/QuocAnhtapcode/K5-Track2-DAY26-HoangQuocAnh-2A202603707-LLMOps-AgentOps-Release-Observability/pull/2) (`cp5-hotfix` → `main`, **đóng, không merge**). Check `eval-gate / gate` **failing**; log CI: baseline v2 → candidate `v3-hotfix.yaml` `sha256:ebe6bc078e6edcd1` cho **FAIL** với `p95_latency_ratio=1.7662 không đạt (<= 1.3)` và `cost_ratio=16.6667 không đạt (<= 2.0)`, exit code 1. Ảnh [`cp5-pr-red.jpg`](../../submission/evidence/cp5-pr-red.jpg) và log [`cp5-pr-red-log.jpg`](../../submission/evidence/cp5-pr-red-log.jpg) ([run](https://github.com/QuocAnhtapcode/K5-Track2-DAY26-HoangQuocAnh-2A202603707-LLMOps-AgentOps-Release-Observability/actions/runs/48995149231)).

## 7. Bonus

- **B1 — Canary** (`src/lab/canary.py`, `tests/test_my_canary.py`, 5 test pass):
  - `assign`: session đã gán thì trả lại cohort cũ. Session mới thì `canary` nếu chưa abort và `bucket < canary_percent`, và **ghi nhớ** kết quả. `abort`: đặt `aborted=True`, `canary_percent=0`, trả danh sách session đang `canary` đã sắp xếp để drain, **không** cưỡng ép đổi cohort của session đang mở.
  - Test tự viết kiểm tra: (1) ramp 5% → 25% → 50%: session stable (bucket trong [5, 25)) vẫn stable ở mọi lượt, còn session **mới** cùng vùng bucket thì vào canary; (2) hạ tỉ lệ 50% → 5% không đẩy session canary về stable; (3) trên 400 session, toàn bộ map session→cohort giữ nguyên qua cả ramp và tỉ lệ canary ban đầu xấp xỉ 5%; (4) abort trả đúng danh sách canary đã sắp xếp, session đang mở giữ cohort, mọi session mới về stable kể cả khi `set_percent(100)` sau abort; (5) `end_session` giải phóng assignment.
  - Đã chạy mutation test: thay `assign` bằng bản "bốc thăm lại mỗi lượt" (`bucket < percent` không nhớ) thì **4/5 test fail**.
  - **Vì sao hash ổn định theo `session_id` vẫn chưa đủ:** hash cho `bucket` cố định, nhưng **ngưỡng** `canary_percent` thay đổi khi ramp. Nếu mỗi lượt lại tính `bucket < percent_hiện_tại` thì một ticket có bucket 12 là stable ở 5% nhưng sang lượt sau (đã lên 25%) lại thành canary. Hội thoại đổi bundle giữa chừng: prompt hoặc tool schema khác, câu trả lời mâu thuẫn, và metric của canary lẫn với stable. Khi hạ tỉ lệ hoặc abort thì xảy ra chiều ngược lại. Phải **gán một lần lúc mở session và lưu lại**, hash chỉ quyết định cho session mới.
- **B2 — Drift** (`src/lab/drift.py`, `submission/evidence/b2-drift.txt`, `submission/reports/eval-v2-peak.json`):
  - PSI category giữa bộ 20 ticket của tôi và 40 ticket mùa cao điểm: **1.8430 → `drift`**. Đóng góp lớn nhất: `hang_hong` 45% → 5% (0.879), `khac` 0% → 10% (0.690, bị phóng đại vì bucket rỗng được thay bằng eps 1e-4), `giao_tre` 25% → 57.5% (0.271). `sai_dia_chi` chỉ 0.003, `hoan_tien` bằng 0.
  - Metric production (v2, **bundle không đổi**, cùng digest `sha256:ef052d9e795be867`): main `ds-8698bc87ec` score 88.3% [cat 90 / pri 90 / esc 85] so với peak `ds-75ddc28925` score 90.0% [cat **80** / pri 95 / esc 95], p95 1118 → 1136 ms, cost gần như không đổi. Như vậy **metric có đổi dù bundle không đổi**: category_acc tụt 10 điểm (2/20 ticket) vì đầu vào khác, đổi lại priority/escalate tăng nhờ mùa cao điểm nhiều ca giao trễ rõ ràng. Score tổng hợp gần như phẳng (+1.7) nên **che mất** mức tụt của category. Alert chỉ nhìn score sẽ bỏ sót.
  - **Ngưỡng cảnh báo đề xuất** (tránh báo động giả): (1) tính PSI trên **cửa sổ trượt đủ lớn** (≥ 200 ticket/ngày, không phải 20), và **làm trơn Laplace** cho bucket rỗng thay cho eps 1e-4. Riêng `khac` 0% → 10% đã góp 0.69 chỉ vì một bucket rỗng; làm trơn +0.5 thì PSI tổng còn ~1.10, vẫn là drift thật nhưng không bị phóng đại; (2) mức `watch` 0.1–0.2 chỉ ghi log hoặc dashboard; `drift` > 0.2 **liên tục 2 cửa sổ** mới page on-call; (3) chỉ báo động mức cao khi **drift đầu vào đi kèm tụt metric theo từng field** (ví dụ category_acc trên mẫu judge của production tụt > 5 điểm so với baseline của version đó), vì drift mà chất lượng không đổi chỉ cần theo dõi; (4) biết trước mùa cao điểm thì tạo baseline riêng cho peak và so với baseline đó, tránh cảnh báo lặp lại mỗi năm.

## 8. Khó khăn và cách xử lý

- **Không dùng Gemini cho CP1:** tôi không có `GOOGLE_API_KEY`, nên chuyển CP1 sang OpenAI `gpt-4.1-mini`, model nhỏ, nhanh và gọi tool ổn định, cùng phân khúc với Gemini Flash. ADK gọi OpenAI qua `google.adk.models.lite_llm.LiteLlm`, cần cài thêm `litellm` (1.113.3) vào venv. Tôi không thêm `litellm` vào `requirements.txt` vì file này không nằm trong danh sách được sửa, và CI không chạy CP1. `.env.example` giữ nguyên bản gốc vì không nằm trong danh sách được sửa; tôi chỉ thêm `OPENAI_API_KEY` / `OPENAI_MODEL` vào `.env` (không commit). Code vẫn tự quay về Gemini khi không có key OpenAI. Đổi provider không ảnh hưởng instrumentation: OpenInference vẫn sinh span `agent_run`, `call_llm` (có token) và `TOOL`.
- **Chạy lại bằng chứng có trace:** lần chạy đầu thiếu key Langfuse (report `"traced": false`). Sau khi có key, tôi xóa các file do CLI sinh ra và chạy lại toàn bộ bằng `powershell -ExecutionPolicy Bypass -File scratch\run_lab.ps1 -Reset`. Metric giống hệt lần đầu (mock deterministic); chỉ release id, run id, trace id và timestamp đổi. Báo cáo dùng số của lần chạy có trace.
- **Langfuse Cloud đã gỡ API v3 đọc trace:** khi kiểm tra trace bằng `langfuse.api.trace.list(...)`, server trả `410 LANGFUSE_V3_API_REMOVED` (endpoint `GET /api/public/traces` bị gỡ từ 2026-11-16). Cách xử lý: đọc qua `lf.api.observations.get_many(...)` (`GET /api/public/v2/observations`, lọc theo `trace_id`, `version`, `user_id`) và `lf.api.scores_v3.get_many_v3(..., fields="details,subject")`. Score chỉ trả `comment` và `subject` khi yêu cầu field group `details,subject`. Phần ghi trace bằng OTel của lab không bị ảnh hưởng.
- **`LAB_ACTOR`:** đặt `LAB_ACTOR=HoangQuocAnh-2A202603707` trong `.env`, nên cột `actor` của audit là tên này thay vì `student-2A202603707`.
- **Trùng tên report:** `eval --bundle release/bundles/v1.yaml --limit 10` mặc định ghi vào `eval-v1-417e8368.json`, **đè** lên report baseline đầy đủ của CP2 (tên chỉ phụ thuộc stem + digest). Tương tự, `eval --dataset peak` của v2 sẽ đè `eval-v2-ef052d9e.json`. Cách xử lý: dùng `--out submission/reports/eval-v1-limit10.json` và `--out submission/reports/eval-v2-peak.json`.
- **Windows PowerShell 5.1:** script `.ps1` không có BOM bị đọc theo ANSI, làm hỏng tham số tiếng Việt (`--reason`). Output tiếng Việt của Python cũng bị lỗi encoding khi pipe. Cách xử lý: lưu script UTF-8 có BOM, đặt `[Console]::OutputEncoding = UTF8` và `PYTHONIOENCODING=utf-8`.
- **json_valid đứng đúng ngưỡng 0.95:** T049 luôn sinh JSON hỏng (`"priority": P3"`) ở cả v1, v2, v3. Mọi candidate tôi thử đều chỉ đạt **sát** ngưỡng. Chỉ cần thêm 1 ticket JSON hỏng là gate FAIL. Đây là rủi ro tôi ghi lại cho vòng sau (ví dụ thêm structured output / JSON schema).

## 9. Tự đánh giá

- Điểm tự chấm theo `RUBRIC.md` :
  - C1: 10/10 (4 trace đúng yêu cầu, đã xác minh qua API; giải thích `run_async` dựa trên mã ADK đang cài và trace Example 1/2 của tôi; trừ điểm nếu coach không chấp nhận việc đổi sang OpenAI)
  - C2: 15/15 (test digest công khai pass, cùng 6 test biên tự viết: thứ tự key lồng nhau, bỏ trường mô tả, từng trường pinned)
  - C3: 25/25 (test gate pass, cùng 17 test biên tự viết: inconclusive ưu tiên hơn fail, đủ 5 check, đúng ngưỡng, baseline = 0, thiếu key/None)
  - C4: 20/20 (v2 nhắm escalate 50% → 85%, có trade-off cost 1.38× / p95 1.06×; audit `paused` → `promoted`)
  - C5: 20/20 (root cause = đổi model, dẫn diff + 2 check hỏng + trace T023/T054; absolute-only không bắt được)
  - C6: 10/10 khi đã nộp link LMS
  - Bonus: B1 5/5, B2 5/5
- Điều tôi học được nhiều nhất: gate không nên hỏi "candidate có tốt không" mà phải hỏi "đã đủ bằng chứng để nó đi tiếp chưa, so với thứ đang chạy". Hotfix của tôi **tốt hơn** về chất lượng (93.3%) nhưng vẫn phải bị chặn vì cost ×16.7. Nếu chỉ có ngưỡng chất lượng thì đó đúng là sự cố "không ai biết production đang chạy gì" ở slide §1. Rollback rẻ vì version bất biến và nhãn thì di động.

## 10. Tài liệu tham khảo

- Tài liệu đã dùng: slide Day26 (§2–§5); Langfuse Cookbook "Observability for Google ADK"; mã nguồn `google-adk` 2.16.1 (`google/adk/runners.py`, `google/adk/workflow/_graph.py`) và `langfuse` 4.18.0 (`propagate_attributes`, `create_trace_id`, `create_score`, `observations.get_many`, `scores_v3`) để xác nhận API; `google/adk/models/lite_llm.py` (LiteLLM cho OpenAI); hướng dẫn migration của Langfuse: https://langfuse.com/faq/all/deprecated-api-migration#traces.
- Công cụ AI đã dùng: Claude Code (Claude Opus 5.5) hỗ trợ đọc đề, gợi ý cài đặt `compute_digest` / `decide` / `decide_and_record` / canary / PSI, viết test biên và test canary, script `scratch/run_lab.ps1`, chuyển CP1 sang OpenAI qua LiteLLM, script kiểm tra trace qua Langfuse API, và nháp báo cáo từ số liệu do CLI sinh ra. Tôi đã đọc lại, chạy lại và chịu trách nhiệm với toàn bộ code và số liệu.
