# Quicker 原生可导入动作 JSON schema

本 skill 的 `assets/PDF去水印_组合动作.json` 是 Quicker 的「原生动作定义」格式，可由 Quicker
面板**右键 →「导入动作」**直接载入（注意「粘贴动作」只认分享网址，不认本地 JSON 文件）。

## 顶层结构（动作对象）

| 字段 | 说明 |
|------|------|
| `ActionType` | `24` = 组合动作（多步骤） |
| `Title` / `Description` | 动作名称 / 描述 |
| `Icon` | 图标，如 `fa:Solid_Eraser` |
| `Data` | **字符串**：内嵌 `{"LimitSingleInstance","SummaryExpression","SubPrograms","Variables","Steps"}` |
| `Id` | 动作唯一 ID（uuid）；重新生成会得到新 ID |
| `UseTemplate` / `TemplateId` | 模板关联，生成时固定即可 |
| `Association` | 文件/文本/图片处理器关联配置（本动作留默认） |

> 关键点：`Data` 是**被 `json.dumps` 序列化后的字符串**，不是嵌套对象。Quicker 解析时先
> 按顶层对象解析，再对 `Data` 字段做一次 `JSON.parse`。

## `Data` 内嵌结构

```json
{
  "LimitSingleInstance": true,
  "SummaryExpression": "$$",
  "SubPrograms": [],
  "Variables": [],
  "Steps": [ ... ]
}
```

## Step 结构

```json
{
  "StepRunnerKey": "sys:runScript",
  "InputParams": { "script": {"VarKey": null, "Value": "..."} },
  "OutputParams": {},
  "IfSteps": [], "ElseSteps": [],
  "Note": "说明", "Disabled": false, "Collapsed": false
}
```

- `StepRunnerKey`：步骤执行器，如 `sys:getSelectedFiles` / `sys:runScript` / `sys:notify`
- `InputParams`：参数表，每个参数值**必须是对象** `{"VarKey": null, "Value": "字面量"}`，
  **不能直接写字符串**
- `Value` 若以 `$$` 开头，则启用 `{var}` 变量插值（变量来自上一步 `OutputParams` 的输出名）

## 本动作使用的步骤链

1. `sys:getSelectedFiles` — 取选中文件；`OutputParams.firstFile → pdfPath`
2. `sys:runScript`（`type=CMD_H`）— 运行 bat：`$$"%DIR%\quicker_pdf.bat" combo "{pdfPath}"`
3. `sys:notify` — 完成提示（`msg` 同样以 `$$` 开头用变量/字面文本）

## 校验

可用本地 `quicker-master/scripts/validate_action.py <file.json>` 校验格式正确性。
本 skill 的 `assets/PDF去水印_组合动作.json` 已通过该校验器（`[OK] Validation passed`）。
