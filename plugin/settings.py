from Components.ActionMap import ActionMap, HelpableActionMap
from Components.ConfigList import ConfigListScreen
from Components.Label import Label
from Components.config import ConfigSelection, configfile
from Components.Sources.StaticText import StaticText
from Screens.Screen import Screen
from Screens.HelpMenu import HelpableScreen
from Screens.MessageBox import MessageBox

from . import _
from .configuration import cfg, duration_choices
from .ui import VERSION

class TimerPlannerSetup(Screen, ConfigListScreen, HelpableScreen):
	skin = """<screen name="TimerPlannerSetup" position="center,center" size="600,300" title="TimerPlanner - Settings">
		<widget source="key_red" render="Label" position="10,10" size="280,32" font="Regular;20" backgroundColor="#9f1313" halign="center" valign="center" />
		<widget source="key_green" render="Label" position="310,10" size="280,32" font="Regular;20" backgroundColor="#176517" halign="center" valign="center" />
		<widget name="config" position="10,55" size="580,110" scrollbarMode="showOnDemand" />
		<widget name="description" position="10,180" size="580,110" font="Regular;19" />
	</screen>"""

	def __init__(self, session):
		Screen.__init__(self, session)
		HelpableScreen.__init__(self)
		self.skinName = ["TimerPlannerSetup", "Setup"]
		self["description"] = Label()
		self["key_yellow"] = StaticText("")
		self["key_blue"] = StaticText("")
		self.setTitle(_("TimerPlanner v%s - Settings") % VERSION)
		self.colorsEntry = ConfigSelection(default="open", choices=[("open", _("Press OK"))])
		self.colorsChanged = False
		self.entries = self.createSetup()
		ConfigListScreen.__init__(self, self.entries, session=session, on_change=self.configChanged, fullUI=True)
		self["config"].onSelectionChanged.append(self.selectionChanged)
		self.selectionChanged()

	def createSetup(self):
		menu = []
		menu.append((_("Hide events"), cfg.hide_started, _("Hide finished events, or both finished and ongoing events.")))
		if cfg.hide_started.value != "true":
			menu.append((4 * " " + _("Show progress bars"), cfg.showprogress, _("Show event progress bars for ongoing events.")))
			menu.append((4 * " " + _("Cursor on current service"), cfg.currentservice, _("Set cursor to the currently playing event when opening TimerPlanner.")))
			menu.append((4 * " " + _("Update event status every minute"), cfg.update_event_status, _("Update progress bars and event colors every minute without reloading EPG data. A full update, including reloading EPG data, is performed by pressing '5'.")))
		menu.append((_("Hide events shorter than"), cfg.minimum_duration, _("Default setting for the minimum duration of displayed events.")))
		menu.append((_("Hide events longer than"), cfg.maximum_duration, _("Default setting for the maximum duration of displayed events.")))
		menu.append((_("Show event duration limits"), cfg.durations, _("The plugin title shows the configured duration limits used to filter events.")))
		menu.append((_("Always show rating"), cfg.showrating, _("Show rating column regardless of the selected sorting mode.")))
		menu.append((_("Colors"), self.colorsEntry, _("Configure the colors used by TimerPlanner.")))
		menu.append((_("Show in extensions menu"), cfg.extensionsmenu, _("Show plugin 'TimerPlanner' in the extension menu.")))
		menu.append((_("Show in event menu"), cfg.eventmenu, _("Show plugin 'TimerPlanner' in the event menu.")))
		menu.append((_("Show in channels selection menu"), cfg.channelcontextmenu, _("Show plugin 'TimerPlanner' in the channel selection context menu.")))
		return menu

	def keySelect(self):
		current = self["config"].getCurrent()
		if current and current[1] is self.colorsEntry:
			self.session.openWithCallback(self.colorsSetupClosed, TimerPlannerColorsSetup)
		else:
			ConfigListScreen.keySelect(self)

	def colorsSetupClosed(self, saved=False):
		if saved:
			self.colorsChanged = True

	def selectionChanged(self):
		current = self["config"].getCurrent()
		self["description"].setText(current[2] if current and len(current) > 2 else "")

	def configChanged(self):
		if self["config"].getCurrent()[1] == cfg.hide_started:
			self.entries = self.createSetup()
			self["config"].setList(self.entries)

	def validDurationRange(self, minimum, maximum):
		if maximum and minimum > maximum:
			self.session.open(MessageBox,
				_("Maximum event duration must not be shorter than minimum event duration."),
				MessageBox.TYPE_ERROR)
			return False
		return True

	def keySave(self):
		if not self.validDurationRange(int(cfg.minimum_duration.value), int(cfg.maximum_duration.value)):
			return
		for entry in self.entries:
			entry[1].save()
		if cfg.hide_started.value == "true":
			cfg.currentservice.save()
			cfg.showprogress.save()
			cfg.update_event_status.save()
		configfile.save()
		self.refreshPlugins()
		self.close(True)

	def keyCancel(self):
		if self["config"].isChanged() or cfg.currentservice.isChanged() or cfg.showprogress.isChanged() or cfg.update_event_status.isChanged():
			self.session.openWithCallback(self.cancelConfirmed, MessageBox,
				_("Close without saving changes?"), MessageBox.TYPE_YESNO, default=False)
		else:
			self.close(self.colorsChanged)

	def cancelConfirmed(self, answer):
		if answer:
			for entry in self.entries:
				entry[1].cancel()
			cfg.currentservice.cancel()
			cfg.showprogress.cancel()
			cfg.update_event_status.cancel()
			self.close(self.colorsChanged)

	def refreshPlugins(self):
		from Components.PluginComponent import plugins
		from Tools.Directories import SCOPE_PLUGINS, resolveFilename
		plugins.clearPluginList()
		plugins.readPluginList(resolveFilename(SCOPE_PLUGINS))


class TimerPlannerDurationSetup(TimerPlannerSetup):

	def __init__(self, session, minimum, maximum):
		TimerPlannerSetup.__init__(self, session)
		self.setTitle(_("TimerPlanner - temporary settings"))
		self.duration = ConfigSelection(default=str(minimum), choices=duration_choices)
		self.maximum = ConfigSelection(default=str(maximum), choices=duration_choices)
		self.entries = [
			(_("Hide events shorter than"), self.duration, _("Temporary minimum event duration. Valid until the plugin is closed.")),
			(_("Hide events longer than"), self.maximum, _("Temporary maximum event duration. Valid until the plugin is closed.")),
		]
		self["config"].setList(self.entries)
		self["key_green"].setText(_("Apply"))
		self["durationActions"] = ActionMap(["OkCancelActions"], {
			"cancel": self.keyCancel,
		}, -2)
		self.selectionChanged()

	def keySave(self):
		minimum = int(self.duration.value)
		maximum = int(self.maximum.value)
		if self.validDurationRange(minimum, maximum):
			self.close((minimum, maximum))

	def keyCancel(self):
		self.close(None)


class TimerPlannerColorsSetup(TimerPlannerSetup):
	skin = """<screen name="TimerPlannerColorsSetup" position="center,center" size="600,400" title="TimerPlanner - Colors">
		<widget source="key_red" render="Label" position="10,10" size="185,32" font="Regular;20" backgroundColor="#9f1313" halign="center" valign="center" />
		<widget source="key_green" render="Label" position="207,10" size="185,32" font="Regular;20" backgroundColor="#176517" halign="center" valign="center" />
		<widget source="key_yellow" render="Label" position="405,10" size="185,32" font="Regular;20" backgroundColor="#988200" halign="center" valign="center" />
		<widget name="config" position="10,55" size="580,245" scrollbarMode="showOnDemand" />
		<widget name="description" position="10,315" size="580,75" font="Regular;19" />
	</screen>"""

	def __init__(self, session):
		TimerPlannerSetup.__init__(self, session)
		self.skinName = ["TimerPlannerColorsSetup", "Setup"]
		self.setTitle(_("TimerPlanner - press 'OK' to adjust the selected color"))
		self["colorActions"] = HelpableActionMap(self, ["ColorActions"], {
			"yellow": (self.resetColor, _("Restore to default color")),
		}, -2)

	def selectionChanged(self):
		TimerPlannerSetup.selectionChanged(self)
		self.updateDefaultButton()

	def updateDefaultButton(self):
		current = self["config"].getCurrent()
		self["key_yellow"].setText(_("Default") if current and current[1].value != current[1].default else "")

	def createSetup(self):
		return [
			(_("Base color"), cfg.colors.base, _("Base color for day, date, time and service name.")),
			(_("Rating"), cfg.colors.rating, _("Color for event ratings.")),
			(_("Ongoing events"), cfg.colors.ongoing, _("Color for titles of ongoing events.")),
			(_("Finished events"), cfg.colors.finished, _("Color for titles of finished events.")),
			(_("Progress bars"), cfg.colors.bars, _("Fill color of event progress bars.")),
			(_("Progress bar borders"), cfg.colors.bars_border, _("Border color of event progress bars.")),
			(_("Current service"), cfg.colors.current, _("Color for day, date and time of the currently playing service.")),
			(_("Original service"), cfg.colors.original, _("Color for the day marking the service to return to when closing TimerPlanner.")),
			(_("Duration limits"), cfg.colors.limits, _("Color for event duration limits shown in the plugin title.")),
		]

	def keySelect(self):
		current = self["config"].getCurrent()
		if current:
			from Screens.ColorPicker import ColorPicker
			entry = current[1]
			self.session.openWithCallback(lambda color: self.colorPicked(color, entry),
				ColorPicker, color=entry.value, step=8)

	def colorPicked(self, color, entry):
		if color is not None:
			entry.value = color
			self["config"].invalidateCurrent()
			self.updateDefaultButton()

	def keyLeft(self):
		pass

	def keyRight(self):
		pass

	def resetColor(self):
		current = self["config"].getCurrent()
		if current:
			current[1].value = current[1].default
			self["config"].invalidateCurrent()
			self.updateDefaultButton()

	def keySave(self):
		changed = self["config"].isChanged()
		for entry in self.entries:
			entry[1].save()
		configfile.save()
		self.close(changed)

	def keyCancel(self):
		if self["config"].isChanged():
			self.session.openWithCallback(self.cancelConfirmed, MessageBox,
				_("Close without saving changes?"), MessageBox.TYPE_YESNO, default=False)
		else:
			self.close(False)

	def cancelConfirmed(self, answer):
		if answer:
			for entry in self.entries:
				entry[1].cancel()
			self.close(False)