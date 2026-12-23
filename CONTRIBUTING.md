# Contributing · 参与贡献

Use a new branch and a synthetic library. Run `./test.sh` to build, test and clean up automatically. Describe the user-visible change, test steps and known limitations. Keep the two README files in sync.

Keep generated apps, runtime files, local instruction files, history, task databases, credentials, model files and logs out of commits. Review the staged diff before pushing. For migration changes, test success, refusal and rollback. Preserve the original library on failure.

请用新分支和虚构资料库开发，运行 `./test.sh` 完成编译、测试和自动清理。说明用户可见的变化、测试步骤和限制。中英文介绍请同步更新。

请勿提交应用产物、运行环境、本机规则、历史记录、任务数据库、凭据、模型文件或日志。推送前核对暂存差异。涉及迁移的改动需验证正常恢复、异常拒绝和回滚，失败时应保留原库。

## Public changes · 公开变更

Keep shared features in the community source tree. Maintain machine-specific adapters outside the checkout. Stage individual files and check both the file list and the contents before committing.

```sh
git diff --cached --name-status
git diff --cached --check
git diff --cached
```

Ignore rules help with untracked files. They cannot remove private text from an already tracked file or from earlier commits. Scan a clean export for secrets before publishing. When in doubt, use a fictional example and keep the original offline.

通用功能在社区源码目录中维护，专属适配留在仓库外。按文件暂存，提交前检查文件清单和实际差异。忽略规则只帮助排除未跟踪文件，无法清理已跟踪文件中的敏感文字或历史记录。发布前请扫描独立导出的公开副本。无法判断是否适合公开的内容，请用虚构示例代替，原件留在本机。
