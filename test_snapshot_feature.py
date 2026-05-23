import time
from order_book import OrderBook
from snapshot_service import SnapshotService, ProtobufSerializer, OrderBookSnapshot, PriceLevel


def test_snapshot_end_to_end():
    print("=" * 60)
    print("快照功能端到端测试")
    print("=" * 60)

    book = OrderBook()

    print("\n[步骤 1] 添加订单到订单簿...")
    for i in range(5):
        price = 100.0 + i * 0.5
        book.add_order(f"B{i:03d}", price, 10 + i * 5, "BUY")
        price = 105.0 + i * 0.5
        book.add_order(f"S{i:03d}", price, 10 + i * 5, "SELL")

    snapshot = book.get_order_book_snapshot()
    print(f"  买单档位: {len(snapshot['buys'])}")
    print(f"  卖单档位: {len(snapshot['sells'])}")

    print("\n[步骤 2] 测试快照生成...")
    service = SnapshotService(book, interval=1.0, max_levels=10)

    snap = service.generate_snapshot()
    print(f"  序列号: {snap.sequence}")
    print(f"  时间戳: {snap.timestamp}")
    print(f"  买单数量: {len(snap.bids)}")
    print(f"  卖单数量: {len(snap.asks)}")

    assert snap.sequence == 1
    assert len(snap.bids) == 5
    assert len(snap.asks) == 5
    assert snap.bids[0].price == 102.0
    assert snap.asks[0].price == 105.0
    print("  ✓ 快照生成正确")

    print("\n[步骤 3] 测试 Protobuf 序列化...")
    serialized = ProtobufSerializer.serialize_snapshot(snap)
    print(f"  序列化后大小: {len(serialized)} 字节")

    deserialized = ProtobufSerializer.deserialize_snapshot(serialized)
    print(f"  反序列化序列号: {deserialized.sequence}")
    print(f"  反序列化买单: {len(deserialized.bids)}")
    print(f"  反序列化卖单: {len(deserialized.asks)}")

    assert deserialized.sequence == snap.sequence
    assert deserialized.timestamp == snap.timestamp
    assert len(deserialized.bids) == len(snap.bids)
    assert len(deserialized.asks) == len(snap.asks)

    for i in range(len(snap.bids)):
        assert abs(deserialized.bids[i].price - snap.bids[i].price) < 0.001
        assert deserialized.bids[i].quantity == snap.bids[i].quantity

    for i in range(len(snap.asks)):
        assert abs(deserialized.asks[i].price - snap.asks[i].price) < 0.001
        assert deserialized.asks[i].quantity == snap.asks[i].quantity

    print("  ✓ Protobuf 序列化/反序列化正确")

    print("\n[步骤 4] 测试最大档位限制...")
    service_5 = SnapshotService(book, max_levels=3)
    snap_5 = service_5.generate_snapshot()
    print(f"  最大3档 - 买单: {len(snap_5.bids)}, 卖单: {len(snap_5.asks)}")
    assert len(snap_5.bids) == 3
    assert len(snap_5.asks) == 3
    print("  ✓ 最大档位限制正确")

    print("\n[步骤 5] 测试回调功能...")
    callback_called = False
    callback_snapshot = None

    def test_callback(snapshot, serialized):
        nonlocal callback_called, callback_snapshot
        callback_called = True
        callback_snapshot = snapshot

    service.add_callback(test_callback)
    service.start()

    time.sleep(2.5)

    service.stop()

    assert callback_called, "回调未被调用"
    assert callback_snapshot is not None
    assert callback_snapshot.sequence >= 2
    print(f"  回调调用次数: 至少 {callback_snapshot.sequence} 次")
    print("  ✓ 回调功能正常")

    print("\n[步骤 6] 测试订单变化后快照更新...")
    book.add_order("B_NEW", 103.0, 100, "BUY")
    snap_after = service.generate_snapshot()
    print(f"  新快照买单第一档: {snap_after.bids[0].price} (数量: {snap_after.bids[0].quantity})")
    assert snap_after.bids[0].price == 103.0
    assert snap_after.bids[0].quantity == 100
    print("  ✓ 订单变化后快照正确更新")

    print("\n" + "=" * 60)
    print("✓ 所有快照功能测试通过!")
    print("=" * 60)


if __name__ == '__main__':
    try:
        test_snapshot_end_to_end()
    except AssertionError as e:
        print(f"\n✗ 测试失败: {e}")
        import traceback
        traceback.print_exc()
