import time
import threading
import struct
from typing import List, Dict, Any, Optional
from dataclasses import dataclass

try:
    import redis
    REDIS_AVAILABLE = True
except ImportError:
    REDIS_AVAILABLE = False

from order_book import OrderBook


@dataclass
class PriceLevel:
    price: float
    quantity: int


@dataclass
class OrderBookSnapshot:
    sequence: int
    timestamp: int
    bids: List[PriceLevel]
    asks: List[PriceLevel]


class ProtobufSerializer:
    @staticmethod
    def _encode_varint(value: int) -> bytes:
        result = bytearray()
        while value > 0x7F:
            result.append((value & 0x7F) | 0x80)
            value >>= 7
        result.append(value & 0x7F)
        return bytes(result)

    @staticmethod
    def _encode_key(field_number: int, wire_type: int) -> bytes:
        return ProtobufSerializer._encode_varint((field_number << 3) | wire_type)

    @staticmethod
    def _encode_double(value: float) -> bytes:
        return struct.pack('<d', value)

    @staticmethod
    def _encode_int64(value: int) -> bytes:
        return ProtobufSerializer._encode_varint(value & 0xFFFFFFFFFFFFFFFF)

    @staticmethod
    def _encode_message(field_number: int, data: bytes) -> bytes:
        return (
            ProtobufSerializer._encode_key(field_number, 2) +
            ProtobufSerializer._encode_varint(len(data)) +
            data
        )

    @staticmethod
    def serialize_price_level(level: PriceLevel) -> bytes:
        data = bytearray()
        data += ProtobufSerializer._encode_key(1, 1)
        data += ProtobufSerializer._encode_double(level.price)
        data += ProtobufSerializer._encode_key(2, 0)
        data += ProtobufSerializer._encode_int64(level.quantity)
        return bytes(data)

    @staticmethod
    def serialize_snapshot(snapshot: OrderBookSnapshot) -> bytes:
        data = bytearray()

        data += ProtobufSerializer._encode_key(1, 0)
        data += ProtobufSerializer._encode_int64(snapshot.sequence)

        data += ProtobufSerializer._encode_key(2, 0)
        data += ProtobufSerializer._encode_int64(snapshot.timestamp)

        for bid in snapshot.bids:
            bid_data = ProtobufSerializer.serialize_price_level(bid)
            data += ProtobufSerializer._encode_message(3, bid_data)

        for ask in snapshot.asks:
            ask_data = ProtobufSerializer.serialize_price_level(ask)
            data += ProtobufSerializer._encode_message(4, ask_data)

        return bytes(data)

    @staticmethod
    def _decode_varint(data: bytes, pos: int) -> tuple[int, int]:
        result = 0
        shift = 0
        while pos < len(data):
            byte = data[pos]
            pos += 1
            result |= (byte & 0x7F) << shift
            if not (byte & 0x80):
                break
            shift += 7
        return result, pos

    @staticmethod
    def _decode_key(data: bytes, pos: int) -> tuple[int, int, int]:
        key, pos = ProtobufSerializer._decode_varint(data, pos)
        field_number = key >> 3
        wire_type = key & 0x07
        return field_number, wire_type, pos

    @staticmethod
    def deserialize_snapshot(data: bytes) -> OrderBookSnapshot:
        snapshot = OrderBookSnapshot(sequence=0, timestamp=0, bids=[], asks=[])
        pos = 0

        while pos < len(data):
            field_number, wire_type, pos = ProtobufSerializer._decode_key(data, pos)

            if field_number == 1 and wire_type == 0:
                snapshot.sequence, pos = ProtobufSerializer._decode_varint(data, pos)
            elif field_number == 2 and wire_type == 0:
                snapshot.timestamp, pos = ProtobufSerializer._decode_varint(data, pos)
            elif field_number == 3 and wire_type == 2:
                length, pos = ProtobufSerializer._decode_varint(data, pos)
                level_data = data[pos:pos + length]
                pos += length
                level = ProtobufSerializer.deserialize_price_level(level_data)
                snapshot.bids.append(level)
            elif field_number == 4 and wire_type == 2:
                length, pos = ProtobufSerializer._decode_varint(data, pos)
                level_data = data[pos:pos + length]
                pos += length
                level = ProtobufSerializer.deserialize_price_level(level_data)
                snapshot.asks.append(level)
            else:
                if wire_type == 0:
                    _, pos = ProtobufSerializer._decode_varint(data, pos)
                elif wire_type == 1:
                    pos += 8
                elif wire_type == 2:
                    length, pos = ProtobufSerializer._decode_varint(data, pos)
                    pos += length
                else:
                    break

        return snapshot

    @staticmethod
    def deserialize_price_level(data: bytes) -> PriceLevel:
        level = PriceLevel(price=0.0, quantity=0)
        pos = 0

        while pos < len(data):
            field_number, wire_type, pos = ProtobufSerializer._decode_key(data, pos)

            if field_number == 1 and wire_type == 1:
                level.price = struct.unpack('<d', data[pos:pos + 8])[0]
                pos += 8
            elif field_number == 2 and wire_type == 0:
                level.quantity, pos = ProtobufSerializer._decode_varint(data, pos)
            else:
                if wire_type == 0:
                    _, pos = ProtobufSerializer._decode_varint(data, pos)
                elif wire_type == 1:
                    pos += 8
                elif wire_type == 2:
                    length, pos = ProtobufSerializer._decode_varint(data, pos)
                    pos += length
                else:
                    break

        return level


class SnapshotPublisher:
    def __init__(self, redis_host: str = '127.0.0.1', redis_port: int = 6379, channel: str = 'orderbook:snapshot'):
        self.redis_host = redis_host
        self.redis_port = redis_port
        self.channel = channel
        self._redis_client = None
        self._connect()

    def _connect(self):
        if REDIS_AVAILABLE:
            try:
                self._redis_client = redis.Redis(
                    host=self.redis_host,
                    port=self.redis_port,
                    socket_timeout=2
                )
                self._redis_client.ping()
                print(f"[SnapshotPublisher] Connected to Redis at {self.redis_host}:{self.redis_port}")
            except Exception as e:
                print(f"[SnapshotPublisher] Redis connection failed: {e}. Running in mock mode.")
                self._redis_client = None
        else:
            print("[SnapshotPublisher] redis-py not installed. Running in mock mode.")
            self._redis_client = None

    def publish(self, snapshot_data: bytes) -> bool:
        if self._redis_client:
            try:
                self._redis_client.publish(self.channel, snapshot_data)
                return True
            except Exception as e:
                print(f"[SnapshotPublisher] Publish failed: {e}")
                return False
        return False

    def close(self):
        if self._redis_client:
            self._redis_client.close()


class SnapshotService:
    def __init__(self, order_book: OrderBook, interval: float = 1.0,
                 redis_host: str = '127.0.0.1', redis_port: int = 6379,
                 channel: str = 'orderbook:snapshot', max_levels: int = 10):
        self.order_book = order_book
        self.interval = interval
        self.max_levels = max_levels
        self._sequence = 0
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._publisher = SnapshotPublisher(redis_host, redis_port, channel)
        self._callbacks = []

    def add_callback(self, callback):
        self._callbacks.append(callback)

    def generate_snapshot(self) -> OrderBookSnapshot:
        book_snapshot = self.order_book.get_order_book_snapshot()

        bids = []
        for level_data in book_snapshot['buys'][:self.max_levels]:
            bids.append(PriceLevel(price=level_data['price'], quantity=level_data['quantity']))

        asks = []
        for level_data in book_snapshot['sells'][:self.max_levels]:
            asks.append(PriceLevel(price=level_data['price'], quantity=level_data['quantity']))

        self._sequence += 1
        return OrderBookSnapshot(
            sequence=self._sequence,
            timestamp=int(time.time() * 1000),
            bids=bids,
            asks=asks
        )

    def _snapshot_loop(self):
        while self._running:
            start_time = time.time()
            try:
                snapshot = self.generate_snapshot()
                serialized = ProtobufSerializer.serialize_snapshot(snapshot)

                self._publisher.publish(serialized)

                for callback in self._callbacks:
                    try:
                        callback(snapshot, serialized)
                    except Exception as e:
                        print(f"[SnapshotService] Callback error: {e}")

            except Exception as e:
                print(f"[SnapshotService] Error in snapshot loop: {e}")

            elapsed = time.time() - start_time
            sleep_time = max(0, self.interval - elapsed)
            time.sleep(sleep_time)

    def start(self):
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._snapshot_loop, daemon=True)
        self._thread.start()
        print(f"[SnapshotService] Started (interval={self.interval}s, max_levels={self.max_levels})")

    def stop(self):
        self._running = False
        if self._thread:
            self._thread.join(timeout=2)
        self._publisher.close()
        print("[SnapshotService] Stopped")
