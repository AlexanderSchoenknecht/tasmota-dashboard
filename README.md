# Tasmota dashboard

**Smart plugs without the vendor app.** From the box to a running schedule, there is no phone app, no account and no cloud: your WiFi details go straight from your computer to the plug, and you control the plug only from your own network.

This is a local web page for plugs that run [Tasmota](https://tasmota.github.io/docs/), an open firmware. Switch them, set schedules and see what each device costs. You don't need an MQTT broker or a home automation server.

An AI assistant can use the plugs too, but **it can only switch the ones you release, and every plug starts locked**.

![Dashboard with pretend plugs](docs/dashboard.png)

The story behind it: [An 8-franc smart plug, and no vendor app](posts/01-no-vendor-app.md)

## What it's good for

| Use | How it helps | Keep in mind |
|---|---|---|
| **3D print farm** | See what each printer draws and costs, and switch idle machines off completely | Let the printer finish, cool down and shut down first. The dashboard doesn't know if a print is running. |
| **Extraction and ventilation fans** | Run them at fixed hours, or switch them from the page | Check that the plug is rated for motors. Don't rely on it where the air must be safe. |
| **Equipment on working hours** | Chargers, compressors, displays and lights are on only when you need them. The schedule runs on the plug, even when your computer is off. | After a power cut, some machines must not start by themselves. Set "After a power cut" to "stay OFF" for those. |
| **Makeshift Wake-on-LAN** | Start a computer that has no working Wake-on-LAN: set its BIOS to power on when the power returns, then switch the plug on | Always shut the computer down properly before you switch the plug off. |
| **Plant and aquarium lights** | Follow sunrise and sunset, or fixed hours | Set your position once, or the sun times are off. |
| **Finding power wasters** | Real use per day and month, from the plug's own meter | Needs a plug with an energy meter. |

For printers, computers and anything else that must not lose power, leave **AI may switch this plug** off.

## Try it without a plug

You need Python 3.10 or newer.

```bash
git clone https://github.com/AlexanderSchoenknecht/tasmota-dashboard.git
cd tasmota-dashboard
python3 -m venv .venv
.venv/bin/pip install .
.venv/bin/tasmota-dashboard --demo
```

On Windows, use `py -m venv .venv` and `.venv\Scripts\` instead of `.venv/bin/`.

The demo opens in your browser with four pretend plugs. It doesn't touch your network.

## Use it with your plugs

Start `.venv/bin/tasmota-dashboard`. A guided setup opens and takes you from a plug in its box to a named plug in your list:

1. **Join the plug's own WiFi** with this computer. A new plug opens one with a name like `tasmota-…` or `Smartplug-…`.
2. **Enter your WiFi** (2.4 GHz). The details go straight from your computer to the plug.
3. **Go back to your normal WiFi** and let the dashboard find the plug.
4. **Give it a name** and decide whether an AI may switch it.
5. **Enter your electricity price,** if you want to see costs.

![The guided setup](docs/wizard.png)

Is the plug already on your WiFi? Then choose **Yes, find it** in the first step. Without a browser, `tasmota-setup` does the WiFi part in the terminal.

## Which plugs work

The plug must run Tasmota. The easiest way is to **buy one with Tasmota already installed**: then the vendor's app is never involved. Look for "Tasmota" in the product name. A plug that needs an app such as Smart Life usually runs other firmware, and has to be [flashed first](https://tasmota.github.io/docs/Getting-Started/).

I use plugs sold with Tasmota 12.4 and an energy meter, bought on AliExpress for about CHF 8 each. Before you buy, check the plug type for your country, the maximum load and the safety marks.

## Energy and costs

Keep the logger running to collect readings:

```bash
.venv/bin/tasmota-logger --every 300
```

There is a [ready-made service file](examples/tasmota-logger.service) for Linux.

**Your electricity price** is one setting for all plugs. The guided setup asks for it once, and you can change it at any time under **⚡ Electricity price** at the top of the page. Enter the full price per kWh from your bill, without fixed monthly fees. When the price changes, add a row with its start date: earlier days keep the old price. Without a price, the dashboard shows kWh only.

All settings are in `~/.tasmota-dashboard/config.yaml`; the [example file](examples/config.yaml) explains them.

![Energy and cost of one plug](docs/energy.png)

## What it does

- **Finds plugs** on your network and recognises them by MAC address, even when their IP address changes.
- **Schedules** by clock time, sunrise or sunset. They are stored on the plug, so they run even when this computer is off.
- **Costs** per day and month, with a projection. They come from the plug's own meter, so nothing is lost while the logger is off.
- **Confirms every switch** by reading the state back from the plug.

![Schedule of one plug](docs/schedule.png)

## Connect an AI assistant (MCP)

The server speaks [MCP](https://modelcontextprotocol.io) and works with any client that can start a local server. Most use a configuration like this, with the full path to your folder:

```json
{
  "mcpServers": {
    "tasmota": { "command": "/full/path/to/tasmota-dashboard/.venv/bin/tasmota-mcp" }
  }
}
```

| Tool | What it does | Which plugs |
|---|---|---|
| `list_plugs` | State, power and energy today | All |
| `get_schedule` | Reads a schedule | All |
| `energy_report` | Energy and cost per day and month | All |
| `switch_plug` | Switches on or off, with a reason | Only released ones |

To release a plug, open its settings in the dashboard and turn on **AI may switch this plug**.

![Settings of one plug](docs/settings.png)

The server has no tool to release a plug, rename it or change its schedule. Every switch and every refused attempt is written to `~/.tasmota-dashboard/events.jsonl`.

## Privacy

- **Your WiFi password is never saved.** It goes to the plug and is not written to any file or log. On the way it travels over the plug's own setup WiFi, which usually has no password, so set plugs up at home and not in a public place. The WiFi step works only on the computer that runs the dashboard.
- **MAC and IP addresses stay on your computer,** in `~/.tasmota-dashboard`, a folder only your user can open on Linux and Mac. An AI assistant never gets them from the MCP server, but it does see plug names, notes, schedules and energy use.
- **In the dashboard they are hidden** behind "Technical details", so you can share a screenshot of the page.
- **When you report a problem,** please leave out `plugs.json`, `events.jsonl` and `config.yaml`. They contain your addresses or settings.
- **The plug asks the internet for the time.** Its schedules need a clock, so Tasmota contacts public time servers. You can point it to your router instead with Tasmota's `NtpServer1` command, if your router offers the time.
- **No usage data is collected.** Streamlit's own statistics are switched off.

## Safety

- **The lock covers this MCP server only.** An assistant that can also run commands or open web pages on your computer could reach the plugs, the dashboard or the settings file directly.
- **There is no login.** The page is only reachable from your own computer, unless you start it with `--lan`. Use that only in a network you trust, and never put it on the internet.
- **Tasmota itself uses plain HTTP.** You can set a web password on your plugs and enter it in `config.yaml`.
- **Never release a plug for anything that is dangerous unattended,** such as heaters, or for anything that must not lose power.

## Limits

- Made for plugs with one switch. On power strips, only the first outlet is handled.
- Tested on a real plug with Tasmota 12.4. The tests use pretend plugs that answer like firmware 14. They run on Linux and Windows. Not tested on Mac.
- Scans one network with up to 254 addresses. A plug with weak WiFi can be missed; scan again.
- One price at a time. Day and night tariffs, or prices that change by the hour, are not supported yet.
- The month projection is an estimate, and fixed fees from your supplier are not included.

## Tests

```bash
.venv/bin/pip install -e ".[test]"
.venv/bin/pytest
```

The tests use pretend plugs and never touch real ones.

## Licence

[MIT](LICENSE). Not affiliated with the Tasmota project.
