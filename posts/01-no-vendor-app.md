# An 8-franc smart plug, and no vendor app

Most smart plugs want a phone app, an account and someone else's cloud before they switch a lamp. Mine need none of that. They cost about CHF 8 each, came with open firmware already installed, and are controlled only from my own network. The dashboard I built for them is now free on GitHub.

## From the box to the first schedule

The plugs run Tasmota, an open firmware. A new plug opens its own WiFi. You join it with your computer, enter your home WiFi in the dashboard, and the plug restarts in your network. A guided setup takes you through it.

Your password goes straight to the plug and isn't saved anywhere else. There is no account to create, and no company that can switch the service off. The one thing the plug asks the internet for is the time, because its schedules need a clock.

## What I use plugs for

- **A large-format 3D printer.** It draws 41 W just standing there. Now it can be switched off completely, after it has shut down properly.
- **Makeshift Wake-on-LAN.** I have a mini PC that is set to start when the power returns. Switch the plug on, and it boots. Just shut the computer down properly before you cut the power.
- **Plant lights.** One draws 91 W for 9.5 hours a day. That's about 0.86 kWh, or 22 Rappen a day at 25 Rappen per kWh.

The same idea fits extraction fans, chargers, displays and any equipment that should only run during working hours. The schedule is stored on the plug, so it keeps running when the computer is off.

## What each device costs

The plugs have a built-in energy meter. You enter your electricity price once, and the dashboard shows what each device costs per day and per month. When the price changes, you add the new one with its start date, and the earlier days keep the old price.

## Letting an AI near the switch

I work with AI agents every day, so I wanted them to be able to use the plugs. I didn't want one to cut the power to a running printer.

So every plug starts locked. An AI can read all of them, but it can only switch the ones I have released by hand, and it has no tool to release one itself. I tested that on a real plug: the AI connection was refused, I released the plug, and then it worked. Every attempt is logged, including the refused ones.

The lock has a limit: it covers this one connection. An AI that can run any command on your computer could go around it.

## What it can't do

- It doesn't know whether a printer is printing. You decide when it's safe to switch off.
- It handles plugs with one switch, not power strips.
- It has no login. Keep it in your own network.
- A cheap plug is still a cheap plug. Check the maximum load and the safety marks, and don't run heaters unattended.

## What has been tested

Switching and the AI lock were tested on one real plug with Tasmota 12.4, from a Linux computer. The guided setup has only run with a pretend plug so far, and nobody has tried the dashboard by hand on Windows or a Mac yet. If you do, I'd like to hear how it went.

## How it was made

I've used a private version at home since November. The public version was written with Claude, an AI coding assistant: I decided what it should do and where the limits are, and Claude wrote the code and the tests.

## Try it

The demo runs with pretend plugs, so you can look around before you buy anything: [tasmota-dashboard on GitHub](https://github.com/AlexanderSchoenknecht/tasmota-dashboard). It's free under the MIT licence. If something doesn't work with your plug, please open an issue and leave out your network addresses.
