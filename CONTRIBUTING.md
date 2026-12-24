# Contributing

Use a new branch and a synthetic library. Run `./test.sh` to build, test and clean up automatically. Explain the change, how you tested it and any remaining limitations. Keep both README files and both guides in sync.

Keep shared features in the community source tree and machine-specific adapters outside the checkout. For migration changes, test successful imports, refusal of invalid data and rollback. A failure must preserve the original library.

Exclude built apps, runtime files, local instructions, history, task databases, credentials, model files and logs. Ignore rules cannot remove sensitive text from tracked files or earlier commits. Stage individual files, review the three checks below and scan a clean export for secrets before publishing.

## 贡献说明

使用新分支和虚构资料库开发。运行 `./test.sh` 完成编译、测试和自动清理。说明改动、测试方法与已知限制。同步更新中英文首页和使用指南。

通用功能在社区版源码目录中维护，专属适配保留在仓库外。修改迁移功能时，请验证正常导入、拒绝无效数据和回滚。失败时必须保留原库。

不能提交应用产物、运行环境、本机规则、历史记录、任务数据库、凭据、模型文件或日志。忽略规则无法删除已跟踪文件或历史提交中的敏感内容。请逐个文件暂存，执行以下三项检查，并在发布前扫描独立导出的副本。

```sh
git diff --cached --name-status
git diff --cached --check
git diff --cached
```
