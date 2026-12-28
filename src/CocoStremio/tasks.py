"""Run blocking work in background threads and deliver results on the GUI thread."""
import itertools
import queue
import threading

from twisted.internet import reactor

from .lang import _


class Pool:
	def __init__(self, size):
		self.size = size
		self.queue = queue.PriorityQueue()
		self.count = itertools.count()
		self.threads = 0

	def run(self, work, done, wanted=None, order=0):
		"""Call done(result, error) on the GUI thread, unless wanted() turned false.

		Lower order goes first, equal order in the sequence of the calls."""
		self.queue.put((order, next(self.count), work, done, wanted))
		if self.threads < self.size:
			self.threads += 1
			threading.Thread(target=self._loop, daemon=True).start()

	def _loop(self):
		while True:
			_order, _number, work, done, wanted = self.queue.get()
			result = error = None
			try:
				if wanted and not wanted():
					continue
				result = work()
			except Exception as err:
				error = err
			reactor.callFromThread(self._deliver, done, wanted, result, error)

	@staticmethod
	def _deliver(done, wanted, result, error):
		if wanted and not wanted():
			return
		try:
			done(result, error)
		except Exception:
			# An exception on the GUI thread would restart the whole receiver GUI.
			import traceback
			traceback.print_exc()


api = Pool(4)
pictures = Pool(6)  # On a Vu+ Uno 4K 18 posters took 0.9 s with 3, 0.4 s with 6 and also with 8.
chores = Pool(1)  # Cleaning up may take long with many files on a share.
tracking = Pool(1)  # One after the other, in the order of the changes.


def explain(error):
	"""Short message for the screen. Never includes the address, it may hold a key."""
	from urllib.error import HTTPError, URLError
	from .core import AddonError
	if isinstance(error, HTTPError):
		return _("The server answered with error %d") % error.code
	if isinstance(error, AddonError):
		return str(error)
	if isinstance(error, URLError) and "CERTIFICATE" in str(error.reason).upper():
		return _("Secure connection failed. Check the date and time of the receiver")
	if isinstance(error, (URLError, OSError)):
		return _("Could not connect")
	return _("The add-on sent an answer that could not be read")
