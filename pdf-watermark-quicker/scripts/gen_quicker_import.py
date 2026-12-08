#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
gen_quicker_import.py — 生成可导入 Quicker 的原生动作 JSON（PDF 去水印·组合动作）

格式参照 C:/Users/kelis/.minimax/skills/quicker-master（references/quicker-json-schema.md）
与真实导出样本 copy_filename.json。

用法:
    python gen_quicker_import.py [--script-dir DIR] [--out FILE]

- --script-dir: bat 启动器所在目录（默认=本脚本同级目录），决定生成 JSON 里 bat 的绝对路径
- --out:        输出 JSON 路径（默认=<脚本同级>/PDF去水印_组合动作.json）

把 scripts/ 目录整体复制到你机器某处后，在该目录直接运行本脚本即可生成指向正确
bat 路径的、可一键导入 Quicker 的 JSON（无需改任何代码）。
"""
import argparse
import json
import uuid
from pathlib import Path


def vp(value):
    return {"VarKey": None, "Value": value}


def step(runner, inputs=None, outputs=None, note=""):
    inp = {}
    for k, v in (inputs or {}).items():
        inp[k] = vp(v) if isinstance(v, str) else v
    return {
        "StepRunnerKey": runner,
        "InputParams": inp,
        "OutputParams": outputs or {},
        "IfSteps": [],
        "ElseSteps": [],
        "Note": note,
        "Disabled": False,
        "Collapsed": False,
    }


def build(script_dir):
    steps = [
        step(
            "sys:getSelectedFiles",
            inputs={"stopIfFail": "1"},
            outputs={"files": None, "firstFile": "pdfPath", "isSuccess": None},
            note="获取资源管理器选中的 PDF（首个文件存入 pdfPath）",
        ),
        step(
            "sys:runScript",
            inputs={
                "operation": "run",
                # $$ 启用 {var} 插值；调用同目录 bat 启动器执行 combo（检测→原生弹窗询问→去除）
                "script": '$$"%s\\quicker_pdf.bat" combo "{pdfPath}"' % script_dir,
                "type": "CMD_H",
                "mode": "low_permission",
                "encoding": "utf-8",
                "outputEncoding": "oem",
                "workingDir": script_dir,
                "runAsAdmin": "0",
                "waitToExit": "1",
                "stopIfFail": "0",
            },
            note="运行 bat 启动器（自动定位 Python）执行组合动作：检测→询问→去除",
        ),
        step(
            "sys:notify",
            inputs={
                "msg": "$$PDF 去水印完成：原目录已生成「_去水印.pdf」文件（无水印则已跳过）。",
                "type": "Info",
            },
            note="处理完成提示",
        ),
    ]

    data = {
        "LimitSingleInstance": True,
        "SummaryExpression": "$$",
        "SubPrograms": [],
        "Variables": [],
        "Steps": steps,
    }

    action = {
        "Row": 1,
        "Col": 3,
        "ActionType": 24,
        "Title": "PDF 去水印（检测→问→去除）",
        "Description": "选中 PDF 右键触发：自动检测水印/推广覆盖物，弹窗询问后生成「原名_去水印.pdf」，原文件保留。",
        "Icon": "fa:Solid_Eraser",
        "Path": None,
        "DelayMs": 0,
        "Data": json.dumps(data, ensure_ascii=False),
        "Data2": None,
        "Data3": None,
        "Children": [],
        "Id": str(uuid.uuid4()),
        "TemplateId": "eab98be8-eb2b-46e9-972f-08de917f8e76",
        "TemplateRevision": 1,
        "UseTemplate": False,
        "LastEditTimeUtc": "2026-07-19T22:40:00.0000000+08:00",
        "SharedActionId": None,
        "ShareTimeUtc": None,
        "CreateTimeUtc": "2026-07-19T22:40:00.0000000+08:00",
        "AsSubProgram": False,
        "SkipWhenStopRunningActions": False,
        "SkipCheckUpdate": False,
        "AutoUpdate": True,
        "KeepInfoWhenUpdate": False,
        "MinQuickerVersion": "",
        "ContextMenuData": "",
        "AllowScrollTrigger": False,
        "EnableEvaluateVariable": True,
        "IsTextProcessor": False,
        "IsImageProcessor": False,
        "Association": {
            "MatchProcess": None,
            "IsImageProcessor": False,
            "ReturnImageFromFirstScreenShotStep": True,
            "IsTextProcessor": False,
            "ReturnTextFromGetSelectedTextStep": True,
            "TextMatchExpression": "",
            "TextMinLength": 0,
            "TextMaxLength": 0,
            "IsHtmlProcessor": False,
            "IsFileProcessor": False,
            "FileMinCount": 0,
            "FileMaxCount": 0,
            "AllowedFileExtensions": "",
            "RequireAllFileMatchExt": False,
            "SearchBoxPlaceholder": "",
            "IsWindowProcessor": False,
            "EnableRealtimeSearch": False,
            "BrowserContextMenu": None,
            "UrlPattern": "",
        },
        "DoNotClosePanel": False,
        "UserLimitation": 0,
    }
    return action


def main():
    here = Path(__file__).resolve().parent
    ap = argparse.ArgumentParser(description="生成可导入 Quicker 的原生动作 JSON")
    ap.add_argument("--script-dir", default=str(here),
                    help="bat 启动器所在目录（默认=本脚本同级目录）")
    ap.add_argument("--out", default=str(here / "PDF去水印_组合动作.json"),
                    help="输出 JSON 路径")
    args = ap.parse_args()

    action = build(args.script_dir)
    json.loads(action["Data"])  # 自校验 Data 字段可独立解析
    Path(args.out).write_text(json.dumps(action, ensure_ascii=False, indent=2), encoding="utf-8")
    print("已生成: %s" % args.out)
    print("动作ID: %s" % action["Id"])
    print("步骤数: %d" % len(json.loads(action["Data"])["Steps"]))


if __name__ == "__main__":
    main()
