# Báo cáo Day 25 — SRE cho dịch vụ LLM

**Học viên** Bùi Thái Sỹ · **MSSV** 2A202604002  
**Máy đo** Intel Core i5-11400H, 6 lõi / 12 luồng, Windows build 26300, Python 3.11.0, seed 25. [Metadata baseline](../results/baseline.json)

## Phần A: SLI, SLO và baseline

**A1.** Availability là tỷ lệ request trả 200 trên toàn bộ request, mục tiêu 99% trong 30 ngày. Với các request thành công, TTFT đo từ lúc gateway nhận request đến token đầu tiên, gồm cả chờ hàng đợi và retry. SLO là p95 TTFT ≤ 800 ms. TPOT đo khoảng cách trung bình giữa các token sau token đầu, phản ánh tốc độ đọc luồng trả lời. Baseline có p95 TTFT 188 ms và p95 TPOT 8,58 ms/token. Theo dõi thêm `good_rate` trên toàn bộ request để thấy cả lỗi lẫn thành công quá chậm. [SLO](slo.json) · [Baseline](../results/baseline.json)

**A2.** Lọc log theo `status == 200`, lấy `ttft_ms` và sắp tăng dần. Cả 137 request đều thành công. Theo cách tính của lab, chỉ số bắt đầu từ 0 là `int(0.95 × 137) = 130`. Giá trị thứ 131 là **188 ms**, khớp `ttft_ms.p95` trong bản tổng hợp. [Log request](../results/baseline.requests.jsonl) · [Baseline](../results/baseline.json)

**A3.** Với 300 request/phút đều trong 30 ngày, tổng tải là 12.960.000 request. Budget 1% cho phép **129.600 request lỗi**, tương đương **432 phút** mất dịch vụ hoàn toàn ở cùng mức tải. Với lỗi một phần hay lưu lượng thay đổi, tính budget theo số request thực tế. [SLO](slo.json)

## Phần B: Resilience dưới chaos

**B1.** Mỗi ô lần lượt ghi tỷ lệ thành công (%), p95 TTFT (ms) và số call provider trên mỗi request. Dấu — nghĩa là toàn bộ request lỗi nên không có mẫu TTFT.

| Policy và số đo | errors | outage | ratelimit |
|---|---|---|---|
| [Starter](../results/before/chaos.json) | 76,81 / 172 / 1,000 | 0 / — / 1,000 | 85,19 / 188 / 1,000 |
| [+ Retry](../results/b1-1-retry/chaos.json) | 94,20 / 218 / 1,232 | 0 / — / 2,000 | 85,19 / 203 / 1,000 |
| [+ Breaker](../results/b1-2-breaker/chaos.json) | 94,20 / 219 / 1,232 | 0 / — / 0,203 | 85,19 / 188 / 1,000 |
| [+ Fallback](../results/b1-3-fallback/chaos.json) | 100 / 188 / 1,290 | 100 / 110 / 1,203 | 85,19 / 203 / 1,074 |
| [Policy cuối](../results/chaos.json) | 100 / 187 / 1,290 | 100 / 109 / 1,203 | 85,19 / 172 / 1,074 |

Ở `errors`, một retry giảm số lỗi từ 16 xuống 4 trên 69 request. Ở `outage`, retry làm tải provider tăng từ 69 lên 138 call mà không cứu được request nào. Breaker giảm còn 14 call. Khi thêm fallback, cả 69 request thành công với tổng cộng 83 call. [Retry](../results/b1-1-retry/chaos.json) · [Breaker](../results/b1-2-breaker/chaos.json) · [Fallback](../results/b1-3-fallback/chaos.json)

**B2.** Gateway thử lại một lần mỗi model cho 502, 503 và 504 vì lỗi upstream, quá tải tạm thời hoặc timeout có thể hết ở lần kế tiếp. Full jitter phân tán thời điểm thử lại. Các lỗi 4xx như sai thông tin xác thực hay sai tham số cần được sửa ở client. Với 429, quyết định dừng retry trên cùng model dựa vào phép đo B3. [Policy](policy.py)

**B3.** Trong cùng 81 request, chờ theo header tăng số thành công từ 69 lên 72 (85,19% → 88,89%) nhưng p95 TTFT tăng từ 203 lên 1.141 ms. Số thành công ngay lần đầu giảm từ 69 xuống 65. Khi quota theo key vừa nạp lại, retry cạnh tranh token với cả request mới. Bảy request thành công sau retry đều quá 800 ms. Vì vậy good rate giảm từ 85,19% xuống 80,25%, trong khi provider nhận 105 call thay vì 87. Chọn bỏ 429 khỏi retry trên cùng model. [Fail fast](../results/b1-3-fallback/chaos.json) · [Chờ theo header](../results/b3-honor/chaos.json) · [Log theo request](../results/b3-honor/chaos-ratelimit.requests.jsonl)

## Phần C: Công bằng giữa tenant và load shedding

**C1.** Chọn tốc độ nạp 10 token/s cho mỗi tenant. Mức này có dư so với tải bình thường 8 req/s của shop. Trong fairness, 5 req/s của shop cộng khoảng 10 req/s duy trì của noisy vẫn dưới capacity khoảng 16 req/s. Với burst 10, lần thử đầu loại 1/137 request baseline. Burst 12 chứa được đợt dồn ngắn và baseline cuối đạt 137/137. Chọn ngưỡng inflight 16 để giới hạn số request đang phục vụ và chờ trên một gateway. [Baseline thử đầu](../results/c-admission/baseline.json) · [Baseline cuối](../results/baseline.json) · [Policy](policy.py)

**C2.** Trước khi giới hạn tải, chỉ 4/36 request của shop và 22/305 của noisy thành công trong 800 ms. Ở lượt cuối, shop đạt **34/36 (94,44%)**, hai request bị shed với 503. Noisy có 194 request bị bucket chặn bằng 429, không có request bị shed với 503 và 111 request đạt mục tiêu. Từ chối sớm giảm số request tranh slot và thời gian xếp hàng của các request được nhận. P95 của shop giảm từ 9.766 xuống **438 ms**. Dư biên so với 90% là **4,44 điểm phần trăm**. Nếu thêm một request trong 36 request đã đo trượt mục tiêu thì còn 33/36 (91,67%), vẫn đạt; thêm hai thì còn 32/36 (88,89%), đã trượt ngưỡng 90%. [Fairness trước](../results/before/fairness.json) · [Fairness cuối](../results/fairness.json)

**C3.** Nếu mỗi replica giữ bucket riêng, tenant có thể dùng tới N lần quota khi tải được chia qua N replica. Trong production, dùng bucket chung theo tenant trong Redis. Một Lua script lấy thời gian, nạp có giới hạn burst, kiểm tra và trừ quota nguyên tử. Định giá theo số token vì prompt dài chiếm nhiều quota hơn prompt ngắn. Có thể giữ trước ngân sách token dự kiến rồi đối soát mức dùng thực khi stream kết thúc. [Các field token trong log](../results/baseline.requests.jsonl)

## Phần D: Capacity, đầu gối, Little's law

**D1.** Lab định nghĩa đầu gối là bậc đầu tiên có good rate dưới 99%. So lượt trước sửa trong `results/before/` với lượt cuối sau sửa P1 trong `results/` (ramp hoàn tất lúc **15:58:50 ngày 11/12/2026**, seed 25). Hash policy của baseline và ramp cuối cùng khớp `policy.py`: `ff588184118b33548db8e14907139bf879cba565dbbfce63ca95e863ff025c43`. Trường `first_step_below_slo_rps` là **20 req/s cả trước và sau**; bậc 16 vẫn có good rate 100%. [Meta trước](../results/before/ramp_meta.json) · [Meta cuối](../results/ramp_meta.json) · [Baseline cuối](../results/baseline.json)

| Offered load (req/s) | Goodput trước sửa (req/s) | Goodput sau sửa, lượt cuối (req/s) |
|---:|---:|---:|
| 4 | 3,50 | 3,50 |
| 8 | 6,33 | 6,33 |
| 12 | 11,83 | 11,83 |
| 16 | 17,50 | 17,50 |
| 20 | 7,67 | 16,67 |
| 24 | 8,50 | 16,50 |
| 28 | 3,50 | 16,50 |

Goodput là số request thành công có TTFT ≤ 800 ms chia cho cửa sổ phát tải 6 giây. Offered load là tốc độ kỳ vọng của lịch đến Poisson; ở bậc 16 thực tế có 105 request trong 6 giây, nên goodput 17,50 req/s có thể cao hơn offered load danh nghĩa. Sau sửa, goodput ở 24 và 28 req/s giữ được 16,50 req/s thay vì sụt mạnh, nhưng p95 TTFT đều là **813 ms**, đã vượt SLO 800 ms. Ở bậc 28, success rate là 59,89% còn good rate là 55,93%: shed bảo vệ phần tải được nhận nhưng không khiến toàn bộ offered load đạt SLO. [Ramp trước](../results/before/ramp.csv) · [Ramp cuối](../results/ramp.csv) · [Cách phát tải và tính goodput](../lab.py)

**D2.** Baseline cuối (15:57:19 cùng ngày) có 137 request, mỗi request xuất 32 token. Trung bình `total_ms` là **400,365 ms**; kiểm lại bằng TTFT trung bình 139,423 ms cộng 31 khoảng token × TPOT trung bình 8,416 ms ≈ 400,328 ms (sai khác do làm tròn log). Lấy thời gian này làm xấp xỉ thời gian giữ slot, Little cho L ≈ 16 × 0,400365 = **6,41 request**, gần 6 decode slot của main-large. Capacity suy ngược là **6 / 0,400365 ≈ 14,99 ≈ 15,0 req/s**. Con số 15,1 req/s trong bản trước dùng baseline cũ 396,4 ms; ở đây dùng lại số của lượt cuối. [Log baseline cuối](../results/baseline.requests.jsonl) · [Slot của provider](../vlab/provider.py)

So trực tiếp với `max_goodput_rps = 17,50` của ramp cuối: đỉnh quan sát cao hơn ước lượng Little **2,51 req/s, khoảng 16,8%** (nếu dùng số cũ 15,1 thì chênh 2,4 req/s, khoảng 15,9%). Hai số đo khác phạm vi: `total_ms` ở gateway gồm cả chờ và overhead ngoài thời gian giữ decode slot, nên dùng toàn bộ thời gian đó làm mẫu số có thể đánh giá thấp capacity provider. Ngoài ra, Little áp dụng cho trung bình ở trạng thái ổn định, còn mỗi bậc ramp chỉ phát tải 6 giây, có burst Poisson và đếm cả request hoàn tất khi đã ngừng phát tải rồi vẫn chia cho 6 giây. Goodput chỉ yêu cầu thành công và TTFT đạt ngưỡng, không yêu cầu toàn bộ stream hoàn tất trong 800 ms. Vì vậy 17,50 là đỉnh goodput quan sát trong phép đo ngắn, chưa chứng minh capacity bền vững 17,50 req/s; chênh lệch không có nghĩa định luật Little sai. Muốn xác định phần đóng góp của từng nguyên nhân cần đo trực tiếp thời gian giữ slot và chạy tải dài hơn ở trạng thái ổn định. [Meta ramp cuối](../results/ramp_meta.json) · [Ramp cuối](../results/ramp.csv) · [Cách tính của harness](../lab.py)

**D3.** Trước khi tính replica phải kiểm tra quota theo phân bố tải. Giả sử 60 req/s được chia đều cho **3 tenant, mỗi tenant 20 req/s**. Policy hiện tại nạp **10 request/s/tenant**, burst 12 request. Nếu dùng bucket chung theo tenant như C3, sau khi hết burst, trần nhận tải do quota là `Σ min(tải tenant, quota tenant) = 3 × min(20, 10) = 30 req/s`, trước cả giới hạn provider và shedding. Vì vậy thêm replica vẫn không thể phục vụ đủ 60 req/s với quota hiện tại. Nếu tải lệch, phải tính từng tenant; quota chưa dùng của tenant này không tự chuyển sang tenant khác. Bucket riêng ở mỗi replica sẽ nhân quota ngoài ý muốn, không đáp ứng giả định quota chung. [Quota hiện tại](policy.py)

Phép tính replica dưới đây là **kịch bản quy hoạch có điều kiện**: nâng quota chung của từng tenant lên ít nhất 20 req/s cho phân bố đều nói trên, chọn burst và dư địa quota phù hợp rồi kiểm thử; giữ nguyên độ dài prompt/output như baseline, có đủ quota input-token theo key ở provider và phân tải đều qua các replica. Với tải lệch phải nâng quota theo tải của từng tenant, không chỉ nâng tổng quota. Đây là giả định triển khai, chưa phải cấu hình hay kết quả đã kiểm chứng của lab hiện tại.

Chọn tải mục tiêu 70% capacity Little của lượt cuối: mỗi replica provider phục vụ khoảng 0,70 × 14,99 = **10,49 req/s**. Cho 60 req/s cần `ceil(60 / 10,49)` = **6 replica provider**, triển khai **7** nếu cần chịu mất một replica. Ở gateway, 60 × 0,400365 ≈ **24,02 request đồng thời**; với ngưỡng inflight 16 mỗi gateway, chọn **3 gateway** để hai replica còn lại có tổng 32 chỗ khi một replica dừng. Đây là ước lượng từ thời gian baseline, cần kiểm lại tải dài ở 60 req/s sau khi điều chỉnh quota, nhất là khi thời gian phục vụ, xếp hàng hoặc retry tăng. [Baseline cuối](../results/baseline.requests.jsonl) · [Ngưỡng inflight](policy.py)

## Phần E: Cảnh báo, runbook, postmortem

**E1.** Với availability 99%, burn 1× tương ứng 1% request lỗi. Giả sử lưu lượng đều, phần budget tiêu trong cửa sổ dài bằng burn × số giờ / 720. Nếu duy trì burn từ lúc còn nguyên budget, thời gian cạn là 30 ngày / burn. Cả cửa sổ dài và ngắn phải vượt ngưỡng mới kích hoạt. [Rule](alerts.json) · [Replay](../results/alerts.json)

| Mức | Cửa sổ dài / ngắn | Burn | Budget trong cửa sổ dài | Cạn budget sau | Độ trễ đo từ đầu sự cố |
|---|---|---:|---:|---:|---|
| Page nhanh | 1 giờ / 5 phút | 14,4× | 2% | 50 giờ | fast_burn, 34 phút |
| Page chậm | 6 giờ / 30 phút | 6× | 5% | 5 ngày | slow_burn, 273 phút |
| Ticket | 3 ngày / 6 giờ | 1× | 10% | 30 ngày | chronic, 2.200 phút |

`blip` có 30% lỗi trong 3 phút. Lỗi có thể đẩy burn cửa sổ ngắn lên cao, nhưng khi tính trên cả giờ hoặc 6 giờ, tỷ lệ lỗi vẫn dưới ngưỡng page. Replay cho thấy blip tiêu 0,29% budget tháng, chronic chỉ mở ticket và tổng số page nhiễu bằng 0. [Kết quả alert](../results/alerts.json)

**E2. Runbook khi nhận fast-burn-page**

1. **Xác nhận và khoanh vùng.** Ghi phút page và phân công người trực điều phối. Kiểm tra số lỗi / tổng request cho cả 60 phút và 5 phút. Với budget 1%, cả hai phải vượt 14,4% lỗi. Xem lưu lượng mẫu và tách theo `tenant`, `status` để xác định phạm vi. [Rule](alerts.json) · [Kết quả replay](../results/alerts.json)
2. **Tìm đường đi của request.** Trong log gateway, nhóm theo `reason`, `attempts`, `fallback`. Tra `correlation_id` của một lỗi và một thành công cùng tenant trong `trace_id` của span. Xem `attributes["http.response.status_code"]` và `attributes["gen_ai.response.model"]` khi có. Kiểm tra `ttft_ms` trên request thành công. Replay chỉ có số đếm theo phút, nên dùng log gateway của đúng đợt sự cố khi vận hành. [Mẫu request](../results/chaos-outage.requests.jsonl) · [Mẫu span](../results/chaos-outage.spans.jsonl)
3. **Chọn biện pháp theo dấu hiệu.** Nếu `reason=provider_503` hoặc `breaker_open` tăng và `attempts` tăng, kiểm tra provider chính và capacity của fallback. Nếu tỷ lệ request có `fallback=true` tăng, kiểm tra provider chính ngay cả khi `status=200` vẫn chiếm đa số. Fallback có thể đang phục vụ thành công các request mà model chính không xử lý được. Giữ retry có giới hạn, chuyển tải sang model dự phòng đã kiểm tra. Với `provider_429`, kiểm tra quota theo key và hạn chế retry cùng model. Với `tenant_rate_limit`, xác định tenant vượt quota. Với `shed` và TTFT tăng, giảm tải tenant gây burst hoặc bổ sung replica có decode slot. [Log rate limit](../results/chaos-ratelimit.requests.jsonl) · [Log fairness](../results/fairness.requests.jsonl)
4. **Kiểm chứng và chuyển cấp.** Thử thay đổi trên một phần tải. So cửa sổ 5 phút tiếp theo về tỷ lệ lỗi, p95 TTFT, tỷ lệ fallback và call/request. Hoàn tác nếu lỗi hoặc amplification tăng. Nếu vẫn cháy nhanh, gọi chủ provider và báo phạm vi ảnh hưởng cho người phụ trách dịch vụ. Kiểm tra `/readyz` trước khi đưa replica trở lại nhận tải. [Gateway](../vlab/gateway.py)
5. **Đóng sự cố.** Xác nhận burn 1 giờ xuống dưới 1×, cửa sổ 5 phút đã trở lại bình thường, p95 TTFT ≤ 800 ms và lưu lượng phục hồi. Ghi thời điểm, thay đổi đã áp dụng và bằng chứng trước/sau vào timeline.

**E3. Postmortem ngắn — fast_burn**

- **Ảnh hưởng.** Replay mô phỏng 25% request lỗi trong 60 phút. Lỗi vượt mức nền tiêu 4,66% budget 30 ngày. Dữ liệu replay tổng hợp cho toàn dịch vụ nên chưa xác định được tenant hay model bị ảnh hưởng.
- **Timeline.** Phút 7.800 bắt đầu tăng lỗi. Phút 7.834 page nhanh kích hoạt khi cả hai cửa sổ đủ bằng chứng. Phút 7.860 kết thúc khoảng lỗi được tiêm. Độ trễ phát hiện là 34 phút. Replay không ghi nhận thời gian con người phản hồi hoặc hành động khắc phục.
- **Nguyên nhân và bài học.** Nguồn lỗi đã biết là kịch bản tiêm tỷ lệ lỗi trong chuỗi thời gian. Dữ liệu này không đủ để quy lỗi cho model, deploy hay quota. Cửa sổ 1 giờ giúp lọc blip nhưng cần tích lũy lỗi trước khi đánh thức người trực. [Sự cố và mức tiêu budget](../results/alerts.json) · [Kịch bản replay](../lab.py)
- **Action item đề xuất.** **SRE trực, trong 7 ngày:** thêm vào page số lỗi/tổng request ở hai cửa sổ và liên kết tra trace, kiểm tra bằng diễn tập. **Chủ gateway, trong 14 ngày:** diễn tập failover, ghi nhận TTFT và amplification theo tenant trước/sau. **Chủ observability, trong 14 ngày:** replay các ngưỡng ứng viên, so độ trễ với mốc 34 phút và chỉ đề xuất đổi rule khi blip vẫn không page và noise_pages vẫn bằng 0.

## Ghi chú dùng AI

