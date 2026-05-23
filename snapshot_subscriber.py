import time
import sys
from snapshot_service import ProtobufSerializer, OrderBookSnapshot, PriceLevel

try:
    import redis
    REDIS_AVAILABLE = True
except ImportError:
    REDIS_AVAILABLE = False


def format_price_level(level: PriceLevel, side: str) -> str:
    arrow = "▲" if side == "bid" else "▼"
    return f"{arrow} {level.price:10.2f} | {level.quantity:8d}"


def display_snapshot(snapshot: OrderBookSnapshot):
    print("\033[2J\033[H", end="")
    print("=" * 60)
    print(f"订单簿快照 #{snapshot.sequence}  |  时间: {time.strftime('%H:%M:%S', time.localtime(snapshot.timestamp / 1000))}")
    print("=" * 60)
    print(f"{'卖盘 (Asks)':^30}")
    print("-" * 60)

    reversed_asks = list(reversed(snapshot.asks))
    for level in reversed_asks:
        print(f"         {format_price_level(level, 'ask')}")

    print("-" * 60)
    print(f"{'买盘 (Bids)':^30}")
    print("-" * 60)

    for level in snapshot.bids:
        print(f"         {format_price_level(level, 'bid')}")

    print("-" * 60)
    print(f"买盘档位: {len(snapshot.bids)}  |  卖盘档位: {len(snapshot.asks)}")
    print("=" * 60)


def subscribe_snapshots(redis_host: str = '127.0.0.1', redis_port: int = 6379,
                        channel: str = 'orderbook:snapshot'):
    if not REDIS_AVAILABLE:
        print("错误: redis-py 未安装")
        print("请运行: pip install redis")
        return

    try:
        r = redis.Redis(host=redis_host, port=redis_port, decode_responses=False)
        r.ping()
        print(f"已连接到 Redis: {redis_host}:{redis_port}")
        print(f"订阅频道: {channel}")
        print("按 Ctrl+C 退出\n")
    except Exception as e:
        print(f"无法连接到 Redis: {e}")
        print("请确保 Redis 服务器已启动，或运行测试模式")
        return

    pubsub = r.pubsub()
    pubsub.subscribe(channel)

    snapshot_count = 0
    try:
        for message in pubsub.listen():
            if message['type'] == 'message':
                data = message['data']
                try:
                    snapshot = ProtobufSerializer.deserialize_snapshot(data)
                    display_snapshot(snapshot)
                    snapshot_count += 1
                except Exception as e:
                    print(f"解析快照失败: {e}")
    except KeyboardInterrupt:
        print(f"\n已取消订阅，共接收 {snapshot_count} 个快照")
    finally:
        pubsub.close()


def test_serialization():
    print("=" * 60)
    print("Protobuf 序列化/反序列化测试")
    print("=" * 60)

    snapshot = OrderBookSnapshot(
        sequence=123,
        timestamp=int(time.time() * 1000),
        bids=[
            PriceLevel(price=100.5, quantity=100),
            PriceLevel(price=100.4, quantity=200),
            PriceLevel(price=100.3, quantity=150),
        ],
        asks=[
            PriceLevel(price=100.6, quantity=80),
            PriceLevel(price=100.7, quantity=120),
            PriceLevel(price=100.8, quantity=90),
        ]
    )

    print("\n原始快照:")
    print(f"  Sequence: {snapshot.sequence}")
    print(f"  Timestamp: {snapshot.timestamp}")
    print(f"  Bids: {[(l.price, l.quantity) for l in snapshot.bids]}")
    print(f"  Asks: {[(l.price, l.quantity) for l in snapshot.asks]}")

    serialized = ProtobufSerializer.serialize_snapshot(snapshot)
    print(f"\n序列化后大小: {len(serialized)} 字节")

    deserialized = ProtobufSerializer.deserialize_snapshot(serialized)
    print("\n反序列化后:")
    print(f"  Sequence: {deserialized.sequence}")
    print(f"  Timestamp: {deserialized.timestamp}")
    print(f"  Bids: {[(l.price, l.quantity) for l in deserialized.bids]}")
    print(f"  Asks: {[(l.price, l.quantity) for l in deserialized.asks]}")

    assert deserialized.sequence == snapshot.sequence
    assert deserialized.timestamp == snapshot.timestamp
    assert len(deserialized.bids) == len(snapshot.bids)
    assert len(deserialized.asks) == len(snapshot.asks)

    for i in range(len(snapshot.bids)):
        assert abs(deserialized.bids[i].price - snapshot.bids[i].price) < 0.001
        assert deserialized.bids[i].quantity == snapshot.bids[i].quantity

    for i in range(len(snapshot.asks)):
        assert abs(deserialized.asks[i].price - snapshot.asks[i].price) < 0.001
        assert deserialized.asks[i].quantity == snapshot.asks[i].quantity

    print("\n✓ Protobuf 序列化/反序列化测试通过!")


if __name__ == '__main__':
    if len(sys.argv) > 1 and sys.argv[1] == 'test':
        test_serialization()
    else:
        subscribe_snapshots()
