# 合流 · Windows 多模型协作台

输入一个文字任务，合流按任务规模选择直答、起草复核、双方案或完整互审。点击每个节点可看指令、上游资料、输出和失败替补记录。完成后可复制最终稿或导出完整 Markdown。

## 在 Windows 使用

双击桌面「合流」或 `desktop-app\合流.exe`。保留项目目录和 desktop-app 目录的相对位置。按 F2 或点击左下角齿轮打开设置。

- **模型与密钥**　使用已登录的 Codex 和反重力 CLI，在此输入 DeepSeek 官方 API 密钥，点击保存。默认由 Windows DPAPI 加密保存在当前用户的本机，也可取消勾选，仅在本次运行保留。支持 DEEPSEEK_API_KEY 环境变量。清除本机密钥不会清除环境变量。模型调用无需 DSH。
- **分工与额度**　按目标关键词自动选择通用、开发、写作，或按团队偏好自定义。分工界面填的是每项任务允许的步骤尝试次数。根据任务难度使用 1、2、3、6 步，或手动指定规模。订阅降频线默认 20%，保留线默认 5%。DeepSeek 默认每项 0.5 元，每天 3 元。按 [Flash 高峰价](https://api-docs.deepseek.com/zh-cn/quick_start/pricing/) 和最大输出保守预留，使用服务返回的 Token 用量计算估值。用量未知时保留预留，不能替代官方账单。0 表示禁用。设置对新任务生效。请以提交前的分工预览为准。
- **团队角色**　编辑四个角色的名称和职责。模型偏好只在自定义策略下使用。一个角色执行与审阅时可以使用不同模型。
- **数据与隐私**　查看存储和数据流向，可隐藏顶部余额数值。

## 分配原则

| 策略 | 拆解 | 分析 A | 方案 B | 审阅 B | 审阅 A | 汇总 |
|---|---|---|---|---|---|---|
| 通用 | Codex | DeepSeek | Gemini | DeepSeek | Gemini | Codex |
| 开发 | Codex | DeepSeek | Codex | Gemini | Gemini | Codex |
| 写作 | Codex | DeepSeek | Gemini | DeepSeek | Codex | Gemini |

以上是可调整的初始偏好，未对模型做能力排名。调度器遍历满足调用上限的方案，优先让不同模型写作与复核，并兼顾角色偏好、不同执行者和服务覆盖。Claude 默认上限为 0，反重力模型列表出现 Claude 后，需把上限改为 1 并勾选「重要审阅」，才会安排一次对 B 的审阅。不会默认用掉这项额度。

服务出错会先保留已完成步骤，避开出错渠道，按剩余次数重新分配未开始的步骤。额度不足时停止并保留记录。失败、停止和重试已发出的调用都计入本次上限。继续任务不会重置次数。服务商内部请求和实际 token 用量不等于合流的调度次数。未配置某个渠道时，预算允许即可使用剩余渠道。新任务不需要人工传递提示词。

## 讨论与追加调用

完整互审基础流程共 6 步。每项任务默认最多 8 次调用、1 轮讨论。审阅者提出异议后，程序在保留定稿步骤的前提下尝试安排回应、裁决或修订。修订稿重复已有争议、达到轮数或余量不足时结束讨论，保留未解决问题。设置中可选 0 至 2 轮和 6 至 12 次。选择「关闭讨论」仍会执行基础互审。两项限制及每家上限同时生效。

任务内展开「Agent 活动」查看尝试记录，约每 2 秒更新。任务完成后点击步骤可给原稿评分、追问、单步重跑、查看原文和比较新旧版本。追问可携带同一步最近三组问答及原稿摘录。每次追加都要确认，使用原任务剩余次数和预算，同时受当前策略限制。不会自动重试、替换原稿或重跑下游。已发送的请求停止后仍可能产生费用。

## 项目和记录

左上角新建或切换项目。项目独立保存团队、策略、记录、记忆和 UTF-8 文本资料副本，切换项目时会在本次会话保留草稿。选中的资料及未取消勾选的记忆会随任务发给参与模型。历史任务保留当时引用的资料快照。点击「记为决策」可挑选成果加入长期记忆，保存前可编辑。项目区分用于整理数据，同一台电脑上使用同一 Windows 账户的人可以切换项目。

「用量与质量」按当前工作区查看近 7 天、30 天或全部保留记录的调用数、成功率、原稿评分、DeepSeek 费用估算与预留。旧记录缺失的费用不补算。日预算按本机自然日汇总所有工作区，每次调用使用对应任务的预算设置检查。删除任务不会清除当天预留。

## 余额、额度与验证

顶部显示 [Codex 上限窗口](https://learn.chatgpt.com/docs/app-server)、[反重力模型组剩余额度](https://antigravity.google/docs/cli/commands/usage/) 和 [DeepSeek 官方余额](https://api-docs.deepseek.com/api/get-user-balance/)。打开界面时、每个模型交付后、执行中约 30 秒及空闲约 60 秒刷新，也可点击刷新。点击数值查看重置时间、充值和赠送余额。查询失败单独提示。最近 5 分钟内明确用尽的渠道会从新任务分配中排除。工具只报告账号实际提供的窗口，无法从百分比推算剩余对话次数。

「模型与密钥 → 三家联调」会预览一轮虚构读书会任务，确认后才执行。该次预览和任务使用独立限额，Codex、Gemini、DeepSeek 各两次，Claude 为零，不额外重试。DeepSeek [官方接口](https://api-docs.deepseek.com/api/create-chat-completion/) 按用量计费。日常任务应使用首页入口。

## 数据与限制

`.local/runs.sqlite` 中存放明文任务记录。团队、模型列表、策略、密钥密文及桌面浏览器缓存保留在 `.local` 下，均不纳入 Git。发送给参与者或替补渠道的材料包括目标、分工和对应的上游成果。反重力 CLI 通过进程参数接收指令，可能被同机具备权限的进程看见。各 CLI 可能另存历史。避免输入私密数据和不可信指令。当前以文本任务为主，未实现通用文件编辑或检索工作流。退出应用会暂停未完成的工作。

## 从源码运行

需要 Windows x64、WebView2、.NET Framework 4.8、PowerShell 7 和 Python 3.13 x64。使用 `python -m pip install -r requirements.txt` 配置依赖，在应用关闭时运行 `./build.ps1`。脚本编译 C# WinForms 启动程序并准备 Python 嵌入包与 WebView2 SDK。仅运行 `python app.py` 可在本机 8177 端口开发网页，不能和桌面版同时操作同一数据库。桌面版在回环地址随机端口运行，校验会话。

另行安装并登录所需的 Codex 和 [Antigravity CLI](https://antigravity.google/docs/install/)。合流检测 PATH、默认安装位置及可选的 `.local/agy.exe`。新安装或账号计划变更后，点击「刷新反重力模型」。只有 CLI 可见的模型能被调度。不要把登录文件或 API 密钥放入仓库。

离线测试使用 `python -m unittest discover -s tests -v`，前端语法检查使用 Node.js 的 `--check`。安装 Playwright 和 Edge 后，执行 `python tests/window_smoke.py` 可用临时数据库和模拟响应验证界面。版本发布流程见 [项目约定](AGENTS.md) 和 [版本记录](CHANGELOG.md)。

设置交互参考 [AionUi](https://github.com/iOfficeAI/AionUi/wiki/Getting-Started) 和 [VS Code](https://code.visualstudio.com/docs/configure/settings)。异常处理参考 [Paperclip](https://docs.paperclip.ing/experimental/coordinator-workspace/)。
