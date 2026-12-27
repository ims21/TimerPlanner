from os.path import exists
from time import time, perf_counter

from Components.ActionMap import ActionMap, HelpableActionMap
from Components.EpgList import EPGList, EPG_TYPE_SINGLE, Rect
from Components.MultiContent import MultiContentEntryProgress
from Components.config import config
from Screens.EpgSelection import EPGSelection
from Screens.MessageBox import MessageBox
from Tools.Directories import SCOPE_CONFIG, resolveFilename
from enigma import RT_HALIGN_LEFT, RT_VALIGN_CENTER, eListboxPythonMultiContent, eTimer, gFont

from skin import applySkinFactor, parseScale

from . import _
from .configuration import cfg
from .epgdata import collect_events, event_key, selection_index, sort_events
from .services import TimerPlannerServiceEditor, service_name
from .storage import load_legacy_services, load_services

VERSION = "1.13"

def loadColors():
	global COLOR_BASE, COLOR_RATING, COLOR_ONGOING, COLOR_FINISHED
	global COLOR_BARS, COLOR_BARS_BORDER, COLOR_CURRENT, COLOR_ORIGINAL, COLOR_LIMITS

	COLOR_BASE = int(cfg.colors.base.value[1:], 16)
	COLOR_RATING = int(cfg.colors.rating.value[1:], 16)
	COLOR_ONGOING = int(cfg.colors.ongoing.value[1:], 16)
	COLOR_FINISHED = int(cfg.colors.finished.value[1:], 16)
	COLOR_BARS = int(cfg.colors.bars.value[1:], 16)
	COLOR_BARS_BORDER = int(cfg.colors.bars_border.value[1:], 16)
	COLOR_CURRENT = int(cfg.colors.current.value[1:], 16)
	COLOR_ORIGINAL = int(cfg.colors.original.value[1:], 16)
	COLOR_LIMITS = int(cfg.colors.limits.value[1:], 16)

loadColors()

class TimerPlannerList(EPGList):
	"""SingleEPG rows with an additional service column and a shared event list."""
	def __init__(self, selChangedCB, timer, nav):
		self.nav = nav
		self.return_service = None
		EPGList.__init__(self, type=EPG_TYPE_SINGLE, selChangedCB=selChangedCB, timer=timer)
		self.list = []
		self.all_events = []
		self.service_names = {}
		self.minimum_duration = int(cfg.minimum_duration.value)
		self.maximum_duration = int(cfg.maximum_duration.value)

	# Default dimensions use OpenPLi's 720p skin factor. Skin overrides use parseScale.
	columnDefaults = {
		"customWeekdayWidth": 40,
		"customDayDateGap": 12,
		"customDateTimeWidth": 96,
		"customDateEventGap": 8,
		"customEventServiceGap": 10,
		"customServiceWidth": 130,
		"customServiceRatingGap": 0,
		"customRatingWidth": 24,
	}

	def applySkin(self, desktop, parent):
		self.columnDimensions = {}
		remaining = []
		for name, value in self.skinAttributes or []:
			if name in self.columnDefaults:
				try:
					self.columnDimensions[name] = max(0, parseScale(value))
				except (TypeError, ValueError):
					print("[TimerPlanner] Invalid skin attribute %s: %s" % (name, value))
			else:
				remaining.append((name, value))
		self.skinAttributes = remaining
		result = EPGList.applySkin(self, desktop, parent)
		self.l.setFont(1, gFont(self.eventItemFont.family, self.eventItemFont.pointSize - 6))	# day, dete/time
		self.l.setFont(2, self.eventItemFont)							# event
		self.l.setFont(3, gFont(self.eventItemFont.family, self.eventItemFont.pointSize - 8))	# service, rating
		return result

	def recalcEntrySize(self):
		EPGList.recalcEntrySize(self)
		dimensions = {name: applySkinFactor(value) for name, value in self.columnDefaults.items()}
		dimensions.update(getattr(self, "columnDimensions", {}))
		size = self.l.getItemSize()
		width, height = max(0, size.width() - self.sidesMargin), size.height()
		# Allocate the fixed columns from either edge; the event takes the remainder.
		day_width = min(width, dimensions["customWeekdayWidth"])
		date_x = min(width, day_width + dimensions["customDayDateGap"])
		date_width = min(width - date_x, dimensions["customDateTimeWidth"])
		event_x = min(width, date_x + date_width + dimensions["customDateEventGap"])
		rating_width = min(width - event_x, dimensions["customRatingWidth"]) if self.showRating() else 0
		rating_x = width - rating_width
		service_end = max(event_x, rating_x - dimensions["customServiceRatingGap"]) if self.showRating() else width
		service_width = min(service_end - event_x, dimensions["customServiceWidth"])
		service_x = service_end - service_width
		event_width = max(0, service_x - dimensions["customEventServiceGap"] - event_x)
		self.weekday_rect = Rect(0, 0, day_width, height)
		self.datetime_rect = Rect(date_x, 0, date_width, height)
		self.descr_rect = Rect(event_x, 0, event_width, height)
		self.service_rect = Rect(service_x, 0, service_width, height)
		self.rating_rect = Rect(rating_x, 0, rating_width, height)

	def buildSingleEntry(self, service, eventId, beginTime, duration, title):
		if cfg.showrating.value:
			self.sorting = 2
		row = EPGList.buildSingleEntry(self, service, eventId, beginTime, duration, title)
		now = time()
		ended = beginTime is not None and duration is not None and beginTime + duration <= now
		ongoing = beginTime is not None and duration is not None and beginTime <= now < beginTime + duration
		playing = self.nav.getCurrentlyPlayingServiceReference() if ongoing else None
		info_color = COLOR_CURRENT if playing is not None and service == playing.toString() else COLOR_BASE
		event_end = self.descr_rect.x + self.sidesMargin + self.descr_rect.w
		# progress bars for ongoing events
		progress_width = applySkinFactor(40) if ongoing and cfg.showprogress.value else 0
		progress_gap = applySkinFactor(8)
		progress_x = event_end - progress_width
		# SingleEPG offsets the event text after timer icons but keeps its full
		# width. Clip it to our narrower event column so it cannot cover the
		# service or rating columns.
		for index, entry in enumerate(row[1:], 1):
			if entry[0] == eListboxPythonMultiContent.TYPE_TEXT:
				entry = list(entry)
				# Keep secondary columns small; enlarge only the event title.
				entry[5] = 1 if index in (1, 2) else 3
				if index == 2:  # Date/time, immediately after the weekday.
					entry[6] = RT_HALIGN_LEFT | RT_VALIGN_CENTER
				if entry[7] == title and self.descr_rect.x <= entry[1] < self.service_rect.x:
					entry[5] = 2
					entry[3] = max(0, (progress_x - progress_gap if progress_width else event_end) - entry[1])
					entry.extend([None] * max(0, 10 - len(entry)))
					if ended:		# finished events color
						entry[8] = COLOR_FINISHED
						entry[9] = None
					elif ongoing:		# ongoing events color
						entry[8] = COLOR_ONGOING
						entry[9] = None
				if index in (1, 2):		# day, date/time
					entry.extend([None] * max(0, 10 - len(entry)))
					entry[8] = info_color	# row in info_color
					if index == 1 and ongoing and service == (self.return_service or (playing.toString() if playing is not None else None)):
						entry[8] = COLOR_ORIGINAL # colored day (only) for display original service, when plugin starts
					entry[9] = None		# selected row: color from skin
				elif self.showRating() and index == 3:	# rating
					entry.extend([None] * max(0, 10 - len(entry)))
					entry[8] = COLOR_RATING	# rating
					entry[9] = None		# selected row: color from skin
				row[index] = tuple(entry)
		if progress_width: # use two progress bars to give the border a separate color
			height = applySkinFactor(6)
			y = self.descr_rect.y + (self.descr_rect.h - height) // 2
			row.append(MultiContentEntryProgress(	# border only
				pos=(progress_x, y),
				size=(progress_width, height),
				percent=0,
				borderWidth=1,
				foreColor=COLOR_BARS_BORDER,
				foreColorSelected=COLOR_BARS_BORDER))
			row.append(MultiContentEntryProgress(	# colored progress fill without a border
				pos=(progress_x + 1, y + 1),
				size=(progress_width - 2, height - 2),
				percent=int(100 * (now - beginTime) / duration),
				borderWidth=0,
				foreColor=COLOR_BARS,
				foreColorSelected=COLOR_BARS))
		r = self.service_rect
		row.append((eListboxPythonMultiContent.TYPE_TEXT, r.x + self.sidesMargin, r.y, r.w, r.h, 3, RT_HALIGN_LEFT | RT_VALIGN_CENTER, self.service_names.get(service, "<N/A>"), info_color, None)) # service
		return row

	def reload(self, references, sorting=0, filtering=0):
		selected = event_key(self.l.getCurrentSelection())
		now = int(time())
		begin = now - int(config.epg.histminutes.value) * 60
		self.all_events = collect_events(self.queryEPG, references, begin)
		self.service_names = {ref: service_name(ref) or "<N/A>" for ref in {row[0] for row in self.all_events}}
		self.applyView(sorting, filtering, selected=selected, now=now if not sorting else None)

	def applyView(self, sorting, filtering, selected=None, now=None):
		self.sorting = sorting
		rows = self.filtering_epg(self.all_events, filtering) if filtering else self.all_events
		if cfg.hide_started.value != "false":
			current_time = int(time())
			if cfg.hide_started.value == "ended":
				rows = [row for row in rows
					if row[2] is not None and row[3] is not None
					and row[2] + row[3] > current_time]
			else:
				rows = [row for row in rows
					if row[2] is not None and row[2] >= current_time]
		if self.minimum_duration:
			minimum_seconds = self.minimum_duration * 60
			rows = [row for row in rows if row[3] is not None and row[3] >= minimum_seconds]
		if self.maximum_duration:
			maximum_seconds = self.maximum_duration * 60
			rows = [row for row in rows if row[3] is not None and row[3] <= maximum_seconds]
		self.list = self.sortEvents(rows, sorting)
		self.l.setList(self.list)
		self.recalcEntrySize()
		if self.instance is not None and self.list:
			self.instance.moveSelectionTo(selection_index(self.list, selected, now))
		self.selectionChanged()

	def showRating(self):
		return self.sorting == 2 or cfg.showrating.value

	def sortEvents(self, rows, sorting):
		if sorting != 1:
			return sort_events(rows, sorting, self.getEventRating)
		start = perf_counter()
		result = sort_events(rows, sorting, self.getEventRating)
		return result

	def sortSingleEPG(self, sorting):
		# OpenPLi's moveToEventId alone cannot identify a row across multiple services.
		selected = event_key(self.l.getCurrentSelection())
		self.sorting = sorting
		self.list = self.sortEvents(self.list, sorting)
		self.recalcEntrySize()
		self.l.setList(self.list)
		if self.instance is not None and self.list:
			self.instance.moveSelectionTo(selection_index(self.list, selected))
		self.selectionChanged()


class TimerPlannerSelection(EPGSelection):

	def __init__(self, session):
		self._previewOriginalService = None
		self._switchPending = False
		self.custom_ready = False
		self.initialSelection = True
		self.references = []
		# A string selects SingleEPG mode. No dependency on a currently playing service.
		EPGSelection.__init__(self, session, "")
		# EPGSearch injects an EPGSelectActions map at priority -1 into
		# EPGSelection.__init__. Keep our service editor on BLUE at priority -2.
		self["customEPGActions"] = ActionMap(["EPGSelectActions"], {
			"blue": self.blueButtonPressed,
		}, -2)
		self["CatchUpActions"].setEnabled(False)
		self["customPreviewActions"] = HelpableActionMap(self, "TimerPlannerPreviewActions", {
			"play": (self.previewService, _("Preview service")),
			"play_long": (self.returnFromPreview, _("Return to original service")),
		}, -3)
		self["durationFilterActions"] = HelpableActionMap(self, "NumberActions", {
			"2": (self.openDurationFilter, _("Filter by event duration")),
			"5": (self.reloadEPG, _("Refresh EPG")),
		}, -2)
		self.skinName = ["TimerPlannerSelection", "EPGSelection"]
		self["list"] = TimerPlannerList(self.onSelectionChanged, session.nav.RecordTimer, session.nav)
		self["key_blue"].setText(_("Services"))
		self["key_red"].setText(_("Zap"))
		self.custom_ready = True
		self.onShown.append(self.refreshTimerIcons)
		self.eventStatusTimer = eTimer()
		self.eventStatusTimer.callback.append(self.updateEventStatus)
		self.onShown.append(self.updateEventStatus)
		self.onHide.append(self.eventStatusTimer.stop)
		self.onClose.append(self.eventStatusTimer.stop)
		# FallbackTimerList can defer onCreate until remote timers arrive.
		# Always populate at layout time as well; never fill an uncreated widget.
		if self.onCreate not in self.onLayoutFinish:
			self.onLayoutFinish.append(self.onCreate)

	def onCreate(self):
		if not self.custom_ready or self["list"].instance is None:
			return
		self.reloadEPG()

	def reloadEPG(self):
		try:
			path = resolveFilename(SCOPE_CONFIG, "timerplanner.xml")
			services = load_services(path) if exists(path) else load_legacy_services(resolveFilename(SCOPE_CONFIG, "timerplanner.json"))
		except (OSError, ValueError) as error:
			self.references = []
			self["list"].reload([], self.sort_type, self.filtering)
			self.updateTitle()
			self.session.open(MessageBox, _("Cannot load TimerPlanner settings:\n%s") % error, MessageBox.TYPE_ERROR)
			return
		self.references = [ref for ref, name in services]
		self["list"].reload(self.references, self.sort_type, self.filtering)
		if self.initialSelection:
			self.initialSelection = False
			if cfg.currentservice.value and cfg.hide_started.value != "true":
				service = self.session.nav.getCurrentlyPlayingServiceReference()
				if service and service.toString() in self.references:
					now = int(time())
					for i, row in enumerate(self["list"].list):
						if row[0] == service.toString() and row[2] <= now < row[2] + row[3]:
							self["list"].instance.moveSelectionTo(i)
							break
		self.updateTitle()
		self.refreshPartnerboxIcons()

	def refreshPartnerboxIcons(self):
		# Partnerbox patches EPGList's renderer, but our onCreate replaces its
		# timer-list fetch. Fetch via its own API, without SingleEPG's one-service
		# filter. Its async callback invalidates the list when timers arrive.
		fetch = getattr(self, "GetPartnerboxTimerlist", None)
		if callable(fetch):
			if not hasattr(self, "partnerboxentry"):
				self.PartnerboxInit(False)
			self.filterRef = False
			fetch()

	def updateTitle(self):
		title = "TimerPlanner - " + (_("Events by time"), _("Events alphabetically"), _("Events by rating"))[self.sort_type]
		title += self.getEventsLength()
		if self.filtering:
			title += " " + self.getTimespanText()
		self.setTitle(title)

	def getEventsLength(self):
		if cfg.durations.value:
			minimum = cfg.minimum_duration.value
			maximum = cfg.maximum_duration.value
			if minimum == maximum == "0":
				return ""
			txt = _("length")
			if minimum != "0":
				txt += " " + _("from %s") % minimum
			if maximum != "0":
				txt += " " + _("to %s") % maximum
			return ", " + r"\c%08X%s %s\C" % (COLOR_LIMITS, txt, _("minutes"))
		return ""

	def setSortDescription(self):
		EPGSelection.setSortDescription(self)

	def yellowButtonPressed(self):
		self.sort_type = (self.sort_type + 1) % (3 if config.epg.ratingsort.value else 2)
		self["list"].reload(self.references, self.sort_type, self.filtering)
		self.setSortDescription()
		self.updateTitle()

	def fillFilteredSingleEPG(self, timespan):
		# Used by the inherited STOP, 1/4, 3/6 and filter-default actions.
		selected = event_key(self["list"].l.getCurrentSelection())
		self["list"].applyView(self.sort_type, self.filtering, selected=selected)
		self.updateTitle()

	def setSingleEpgTitle(self):
		self.updateTitle()

	def furtherOptions(self):
		from Screens.ChoiceBox import ChoiceBox
		from Components.PluginComponent import plugins
		from Plugins.Plugin import PluginDescriptor
		menu = []
		event = self["list"].getCurrent()[0]
		if event:
			for plugin in plugins.getPlugins(where=PluginDescriptor.WHERE_EVENTINFO):
				if 'selectedevent' in plugin.fnc.__code__.co_varnames:
					menu.append((plugin.name, lambda plugin=plugin: self.runPlugin(plugin)))
		menu.append((_("Timer Overview"), self.openTimerOverview))
		keys = (["1", "2", "3", "4", "5", "6", "7", "8", "9", "0", "red", "green", "yellow", "blue"] + ["dummy"] * len(menu))[:len(menu)]

# for ColorPicker - begin
		menu.append(("Color picker (test)", self.openColorPicker))
		keys.append("dummy")
# for ColorPicker - end

		menu.append((_("Settings"), self.openSettings))
		keys.append("menu")
		def selected(choice):
			if choice:
				choice[1]()
		dialog = self.session.openWithCallback(selected, ChoiceBox, list=menu, keys=keys)
		dialog.setTitle(_("TimerPlanner - Select action"))

# for ColorPicker - begin
	def openColorPicker(self):
		from .ColorPicker import ColorPicker
		self.session.openWithCallback(self.colorPicked, ColorPicker, color="#808080", step=8)

	def colorPicked(self, color):
		if color is not None:
			self.session.open(MessageBox, "Selected color: %s" % color, MessageBox.TYPE_INFO)
# for ColorPicker - end

	def openDurationFilter(self):
		from .settings import TimerPlannerDurationSetup
		self.session.openWithCallback(self.durationFilterSelected,
			TimerPlannerDurationSetup, self["list"].minimum_duration, self["list"].maximum_duration)

	def durationFilterSelected(self, limits):
		if limits is None:
			return
		self["list"].minimum_duration, self["list"].maximum_duration = limits
		selected = event_key(self["list"].l.getCurrentSelection())
		self["list"].applyView(self.sort_type, self.filtering, selected=selected)
		self.updateTitle()

	def openSettings(self):
		from .settings import TimerPlannerSetup
		self.session.openWithCallback(self.settingsSaved, TimerPlannerSetup)

	def settingsSaved(self, saved=False):
		if saved:
			loadColors()
			self["list"].minimum_duration = int(cfg.minimum_duration.value)
			self["list"].maximum_duration = int(cfg.maximum_duration.value)
			if cfg.hide_started.value != "true":
				self.initialSelection = True
			self.reloadEPG()

	def blueButtonPressed(self):
		self.serviceEditorSettings = (
			cfg.hide_started, cfg.minimum_duration,
			cfg.maximum_duration, cfg.showrating, cfg.currentservice,
			cfg.showprogress,
		)
		self.serviceEditorValues = tuple(item.value for item in self.serviceEditorSettings)
		self.session.openWithCallback(self.servicesEdited, TimerPlannerServiceEditor)

	def servicesEdited(self, saved=False):
		if self.serviceEditorValues != tuple(item.value for item in self.serviceEditorSettings):
			self.settingsSaved(True)
		elif saved:
			self.reloadEPG()

	def _switchService(self, reference, original=None, retval=None, adjust=False):
		# Use the same timeshift confirmation as normal E2 channel zapping.
		if self._switchPending or reference is None:
			return
		from Screens.InfoBar import InfoBar
		infobar = InfoBar.instance
		same = self.session.nav.getCurrentlyPlayingServiceOrGroup() == reference

		def confirmed(answer):
			self._switchPending = False
			if not answer or (not same and self.session.nav.playService(reference, adjust=adjust) != 0):
				return
			if adjust and infobar is not None and hasattr(infobar, "servicelist"):
				infobar.servicelist.servicelist.setCurrent(reference, True)
			self._previewOriginalService = original
			self["list"].return_service = original.toString() if original is not None else None
			self.refreshTimerIcons()
			if retval is not None:
				EPGSelection.close(self, *retval)

		self._switchPending = True
		if not same and infobar is not None and infobar.session is self.session and hasattr(infobar, "checkTimeshiftRunning"):
			infobar.checkTimeshiftRunning(confirmed)
		else:
			confirmed(True)

	def previewService(self):
		cur = self["list"].getCurrent()
		current = self.session.nav.getCurrentlyPlayingServiceOrGroup()
		if cur and cur[1] and current is not None and current != cur[1].ref:
			original = self._previewOriginalService if self._previewOriginalService is not None else current
			self._switchService(cur[1].ref, original=original)

	def returnFromPreview(self):
		if self._previewOriginalService is not None:
			self._switchService(self._previewOriginalService)


	def close(self, *retval):
		if self._switchPending:
			return
		if self._previewOriginalService is not None:
			self._switchService(self._previewOriginalService, retval=retval)
		else:
			EPGSelection.close(self, *retval)

	def zapTo(self):
		cur = self["list"].getCurrent()
		if cur and cur[1]:
			self._switchService(cur[1].ref, retval=(True,), adjust=True)

	def prevService(self):
		# PREV / NEXT in OpenPLi's EPGSelectActions.
		if self["list"].instance is not None and self["list"].list:
			self["list"].instance.moveSelectionTo(0)

	def nextService(self):
		if self["list"].instance is not None and self["list"].list:
			self["list"].instance.moveSelectionTo(len(self["list"].list) - 1)

	def nextBouquet(self):
		self["list"].instance.moveSelection(self["list"].instance.pageDown)

	def prevBouquet(self):
		self["list"].instance.moveSelection(self["list"].instance.pageUp)

	def updateEventStatus(self):
		self.eventStatusTimer.stop()
		if cfg.update_event_status.value and cfg.hide_started.value != "true":
			self["list"].l.invalidate()
			# Schedule just after the next full minute of the box clock.
			self.eventStatusTimer.start(int((60 - time() % 60) * 1000) + 20, True)

	def refreshTimerIcons(self):
		# Rebuild cached rows after returning from timer dialogs/overview.
		self["list"].l.invalidate()

	def onSelectionChanged(self):
		EPGSelection.onSelectionChanged(self)
		self.refreshTimerIcons()
		cur = self["list"].getCurrent()
		self["Service"].newService(cur[1].ref if cur and cur[1] else None)
		self["key_red"].setText(_("Zap") if cur and cur[1] else "")
