# 河湾社区剧场演出提示接力

周宁按《纸灯》的段落登记现场用语，陈禾用值班职责表排好办理路线。道具备台、侧台与交件岗依次确认实收。舞监查到第一处欠件后沿原单补送，接班舞监按签存清单核实原文、线路版和实收顺序。

## 运行

使用 Python 3.11 标准库。完整正常回归入口由平台提供。在项目根目录执行：

```sh
python3 -B check_project.py
python3 -B -m tests.test_workday
```

工作日演示在测试临时目录启动独立数据库和真实回环 HTTP 服务，从工位登记、剧目发布和线路预览走到两张道具单的固定清单。可另开终端启动持久服务。下例在项目下创建现场目录，四个工位和舞监第一次启动使用同一份现场核验材料：

```sh
mkdir -p local
python3 -B -c 'from pathlib import Path; import secrets; Path("local/site.key").write_text(secrets.token_hex(32), encoding="ascii")'
python3 -B -m stations.http_service --directory local/A --station A --port 8101 --key-file local/site.key
python3 -B -m stations.http_service --directory local/B --station B --port 8102 --key-file local/site.key
python3 -B -m stations.http_service --directory local/C --station C --port 8103 --key-file local/site.key
python3 -B -m stations.http_service --directory local/D --station D --port 8104 --key-file local/site.key
python3 -B -m settlement.office_http --directory local/office --port 8100 --key-file local/site.key --sample \
  --peer A=http://127.0.0.1:8101 --peer B=http://127.0.0.1:8102 --peer C=http://127.0.0.1:8103 --peer D=http://127.0.0.1:8104
```

仅首次配置现场目录时创建密钥文件。已初始化的目录保存核验材料和服务身份，重开时可省略 `--key-file`。指定不同材料或把已有工位目录交给别的工位会拒绝启动。`--sample` 从 `samples/workday.json` 补录缺少的工位和发布版，保留显式调整过的职责及全部已有业务记录。缺少的发布版仍按有效资料校验，校验失败时本次补录回滚。`--peer` 是舞监本次运行的工位地址配置。服务仅监听 IPv4 回环，在同一可信现场内运行。

## 工作日与接口

标识以字母或数字开头，可含字母、数字、点、下划线和连字符，最长 80 字符。生成的原单号和清单号可直接用于各自的 GET 路径。POST 接收 UTF-8 JSON 对象。字段形态错误返回 400，未找到的资源返回 404。错误对象含 `error`，需要时附诊断字段。

1. 舞监从值班表录入 `POST /stations`，如 `{"station":"A","categories":["props"]}`。该入口显式更新本站类别；`GET /stations/A` 可复查。
2. `POST /programs` 发布 `{"revision":"paper-lantern-1","segments":[{"segment":"s1","cues":[{"cue":"set-lantern","category":"props","body":"摆好纸灯"}]}]}`。段落及提示保持提交次序，提示号在修订内唯一。正文按原字符保存。成功返回 201 和完整修订，`GET /programs/paper-lantern-1` 按号复核。空白正文、空段落或未知类别返回 400，已占修订号返回 409。
3. 领班将 `{"category":"props","stations":["A","B","C"],"terminal":"C"}` 送至 `POST /routes/preview`。200 的 `stops` 含各岗及整数 `position`。422 的 `problems` 给出 `code`、`position`、`station`，空线路的相应位置为空。给同一对象加 `"route":"props-line","version":"v1"` 送至 `POST /routes`。合法发布为 201，合法占号为 409。`GET /routes/props-line/v1` 返回固定发布版。
4. 舞监 `POST /rounds` 提交 `{"round":"evening","program":"paper-lantern-1","routes":[{"route":"props-line","version":"v1"}]}`。201 返回带 `proof` 的固定轮视图。轮号已用或发布版不存在为 409。将完整响应作为 `view`，连同各自 `station` 送到相应工位的 `POST /station-rounds`。同视图为 200，替换同轮固定视图为 409。舞监 `GET /rounds/evening` 查看原视图和 `open`、`stopped` 或 `closed` 状态。
5. `POST /issues` 提交 `{"round":"evening","cue":"set-lantern","route":"props-line","request":"first"}`，200 返回完整原单。轮内请求号同参可复领，异参和停发后首次请求为 409。未知提示、未知线路或用途不匹配为 404。
6. 将完整原单作为 `issue`，连同 `station`、`request`、`previous` 送至本站 `POST /receipts`。首站的 `previous` 为空，后站用上站响应中完整的 `receipt`。200 响应含 `receipt` 与 `next_station`，末岗为 `null`。缺前证返回 202，可用原请求号补齐。错岗、错单或请求号异参返回 409。工位内请求号按轮区分；同一合法原单以另一请求号重送仍使用原实收及原下一岗。舞监通过工位 `GET /facts/{id}` 读取已提交的实际首执。
7. `GET /issues/{id}` 返回 `issue`、`receipts`、`state` 和 `next_station`。实际位置从站序 1 开始逐个匹配签收；首个确认没有实收的位置为 `missing`，证据不可取得或不一致时为 `pending`，所有位置核齐为 `settled`。缺岗或待核响应的 `next_station` 都指向首个未核齐的位置。查单只读。
8. `POST /rounds/evening/close` 使用空 JSON 对象。停发先于取证提交。欠件或待核返回 202 和 `unsettled`，已受理原单可复领并继续接力。齐备后返回 200 和 `manifest_id`，空轮也可结轮。`GET /manifests/{id}` 读取签存清单，`issues` 按原受理序次，单内 `receipts` 按固定站序。下一轮可选别的已发布版本，旧清单及旧轮查单使用已签内容。

样例的 `props-line` v1 为 A、B、C，末岗 C，v2 为 A、C、B，末岗 B。`lights-line` 为独立的 D 单岗线路。演示中先发摆纸灯，再发移木箱，先办完后一张。手算结果是第一张在 A、B 实收后欠 C，补件后两张的固定清单仍以发单顺序排列。业务序次来自各自数据库中成功提交的整数，不使用钟表时间。完整回归另覆盖资格错误、固定视图冲突、离线实收、跨单前证、提交后失答、停发交错、待核事实及签存后重开。
