# seran-ysm-model-skill

面向 Minecraft **Yes Steve Model（YSM）** 的通用 Codex skill，覆盖建模、动作调试、Blockbench 手调合并和模型包发布。

适用于不同角色与美术风格。比例、块数预算、骨骼名称、动作参数及游戏环境均从当前项目确定。

## 内容

```text
skills/ysm-model-workflow/
├── SKILL.md                 工作流程与按需阅读入口
├── agents/openai.yaml       技能显示信息
├── references/
│   ├── modeling.md          比例、方块组织、面部、配件与表面问题
│   ├── animation.md         动作、状态衔接、接触与穿模
│   └── release.md           手调合并、UV、预览、加载与封版
└── scripts/audit_ysm.py      只读结构检查与包内容比较
```

## 使用 skill

将 `skills/ysm-model-workflow` 整个目录复制到 Codex 的 skills 目录。默认位置是 `~/.codex/skills/`；配置了 `CODEX_HOME` 时使用该目录下的 `skills/`。已有同名目录时先保留旧版，再更新文件。

在能访问项目文件的会话中调用：

```text
使用 $ysm-model-workflow 检查这个 YSM 模型包，定位跑跳切换时腿部抽动的原因，先给方案。
```

也可直接阅读三份参考文档。skill 按具体任务选择相关流程，遵守用户要求的讨论、修改与确认阶段。

## 独立使用检查脚本

需要 **Python 3.9+**，仅使用标准库。从仓库根目录运行，将示例路径替换为实际文件：

```bash
python skills/ysm-model-workflow/scripts/audit_ysm.py /path/to/model.bbmodel
python skills/ysm-model-workflow/scripts/audit_ysm.py /path/to/model.zip
python skills/ysm-model-workflow/scripts/audit_ysm.py /path/to/release.zip --compare /path/to/installed-pack
```

输出 JSON 报告。退出码 `0` 表示所覆盖的检查通过，`1` 表示输入、结构或内容比较存在问题；`warnings` 应结合导出器判断。

支持普通 `spec=2` 玩家包、ZIP 及 Blockbench JSON。目录输入指向含 `ysm.json` 的包根。它能统计元素与动画、检查部分结构和引用、发现隐藏但开启导出的元素，并比较相对路径和文件哈希。

它不替代完整 YSM 校验器，不执行 Molang、动画混合或游戏碰撞，也不解密 `.ysm`。离线检查通过后，涉及游戏状态的修改仍须在目标版本验证。

## 参考资料

- [YSM 官方项目结构](https://yesstevemodel.github.io/wiki/struct/)
- [YSM 模型格式说明](https://yesstevemodel.github.io/en/wiki/type/)
- [Blockbench 源码](https://github.com/JannisX11/blockbench)

这是独立整理的工作流，具体格式与接口以项目所用版本为准。
