"""客户端子系统：全平台桌面客户端的注册、绑定、配置下发、在线控制与同步。

模块：
- registry   客户端注册 / 密钥 / 配置（AES-GCM 加密）/ 设备映射 / 同步入库
- gateway    WebSocket 网关：在线连接、命令转发、配置推送、心跳
- remote     RemoteBackend：把 DeviceBackend 接口转发到在线客户端
- routing    RoutingBackend：按设备来源选择本地 adb 或客户端中继
"""
