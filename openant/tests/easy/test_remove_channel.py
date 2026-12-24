import collections
import threading
import unittest
from unittest.mock import MagicMock, patch

from openant.base.message import Message
from openant.easy.node import Node


def _node_with(channel):
    """A Node without a USB stick: the channel list and the event queue."""
    node = Node.__new__(Node)
    node.channels = [channel]
    node._events = collections.deque()
    node._event_cond = threading.Condition()
    return node


def _closes_like_a_stick(node, channel, order):
    """Close is answered at once; EVENT_CHANNEL_CLOSED comes 50 ms later; an unassign
    before that is refused, as the stick does (about 240 ms on an ANTUSB-m)."""
    state = {"closed": False}

    def close():
        order.append("close")

        def closed():
            state["closed"] = True
            with node._event_cond:
                node._events.append(
                    (channel.id, 1, [Message.Code.EVENT_CHANNEL_CLOSED])
                )
                node._event_cond.notify_all()

        threading.Timer(0.05, closed).start()

    def unassign():
        if not state["closed"]:
            raise Exception("Responded with error 21: CHANNEL_IN_WRONG_STATE")
        order.append("unassign")

    channel.close.side_effect = close
    channel._unassign.side_effect = unassign


class RemoveChannelTests(unittest.TestCase):
    def test_open_channel_is_unassigned_once_the_stick_has_closed_it(self):
        channel = MagicMock(id=0)
        node = _node_with(channel)
        order = []
        _closes_like_a_stick(node, channel, order)
        with patch("openant.easy.node._logger") as logger:
            node.remove_channel(channel)
        logger.error.assert_not_called()
        self.assertEqual(order, ["close", "unassign"])
        self.assertEqual(node.channels, [])

    def test_the_close_event_of_another_channel_does_not_count(self):
        channel = MagicMock(id=1)
        node = _node_with(channel)
        node._events.append((0, 1, [Message.Code.EVENT_CHANNEL_CLOSED]))
        self.assertFalse(
            node._wait_for_channel_event(1, Message.Code.EVENT_CHANNEL_CLOSED, 0.1)
        )
        self.assertEqual(len(node._events), 1)

    def test_channel_closed_already_is_still_unassigned_and_removed(self):
        channel = MagicMock(id=0)
        channel.close.side_effect = Exception(
            "Responded with error 21: CHANNEL_IN_WRONG_STATE"
        )
        node = _node_with(channel)
        with patch("openant.easy.node._logger") as logger:
            node.remove_channel(channel)
        logger.error.assert_not_called()
        channel._unassign.assert_called_once()
        self.assertEqual(node.channels, [])

    def test_remove_by_id_whatever_its_place_in_the_list(self):
        for wanted in range(3):
            channels = [MagicMock(id=i) for i in range(3)]
            node = _node_with(channels[0])
            node.channels = list(channels)
            for channel in channels:
                channel.close.side_effect = Exception("closed already")
            node.remove_channel_id(wanted)
            self.assertEqual(
                [c.id for c in node.channels], [i for i in range(3) if i != wanted]
            )
            channels[wanted]._unassign.assert_called_once()

    def test_remove_by_an_unknown_id_changes_nothing(self):
        channel = MagicMock(id=0)
        node = _node_with(channel)
        node.remove_channel_id(5)
        self.assertEqual(node.channels, [channel])
        channel.close.assert_not_called()


class TransTypeTests(unittest.TestCase):
    def _device(self, **kwargs):
        from openant.devices.common import AntPlusDevice

        with patch.object(AntPlusDevice, "open_channel"):
            return AntPlusDevice(MagicMock(), device_type=0x78, **kwargs)

    def test_master_default_is_five(self):
        self.assertEqual(self._device(master=True).trans_type, 5)

    def test_given_trans_type_is_kept(self):
        self.assertEqual(self._device(master=True, trans_type=0x15).trans_type, 0x15)
        self.assertEqual(self._device(trans_type=1).trans_type, 1)

    def test_slave_default_is_wildcard(self):
        self.assertEqual(self._device().trans_type, 0)


if __name__ == "__main__":
    unittest.main()
