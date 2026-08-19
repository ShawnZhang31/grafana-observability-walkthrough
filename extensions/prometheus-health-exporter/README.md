# Prometheus 健康探测 Exporter

这是第 07 章的可运行扩展开发示例。它在每次 Prometheus 抓取时同步请求依赖系统，生成：

- `training_dependency_up{target,url}`
- `training_dependency_probe_duration_seconds{target,url}`

设计要点：

- 目标名与 URL 来自配置，不把错误文本放入标签。
- 每次 scrape 新建 MetricFamily，目标删除后旧 label value 不会永久残留。
- 设置严格超时，使 exporter 在 Prometheus `scrape_timeout` 内返回。
- 这是课堂实例，生产还应增加 TLS/认证、配置重载、并发上限、exporter 自身指标和单元测试。
