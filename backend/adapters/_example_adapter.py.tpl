# 复制为 xxx_adapter.py 后生效（下划线开头不会被自动加载）
NAME = "example_adapter"
EXTENSIONS = [".example"]

def matches(path, info):
    return info.get("ext") in EXTENSIONS

def handle(path, info):
    # TODO: 在这里读取权重并转换为霜迹原型模型（model/*.json），或调用你的推理框架
    return {"ok": True, "note": "example_adapter：已接收 " + info.get("filename", "")}
