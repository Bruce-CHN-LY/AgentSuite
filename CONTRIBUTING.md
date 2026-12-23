# Contributing · 参与贡献

Use a new branch and a synthetic library. Build and test with `./build.sh` and `./test.sh`. Describe the user-visible change, test steps and known limitations. Keep the two README files in sync.

Keep generated apps, runtime files, local instruction files, history, task databases, credentials, model files and logs out of commits. Review the staged diff before pushing. For migration changes, test success, refusal and rollback. Preserve the original library on failure.

请用新分支和虚构资料库开发，运行 `./build.sh` 和 `./test.sh`。说明用户可见的变化、测试步骤和限制。中英文介绍请同步更新。

请勿提交应用产物、运行环境、本机规则、历史记录、任务数据库、凭据、模型文件或日志。推送前核对暂存差异。涉及迁移的改动需验证正常恢复、异常拒绝和回滚，失败时应保留原库。
