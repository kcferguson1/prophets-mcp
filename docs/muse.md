# Using it from Muse, on your phone or Mac

[← Back to the README](../README.md)

Muse, Meta's AI app, can use your library from your Mac and your phone. It joins a small private network made with [Tailscale](https://tailscale.com), a free app that links your own devices. Your computer must be on and awake, unless you add [a second Mac as a backup](#a-second-mac-as-a-backup).

1. **Make a key** and keep it in the Mac's Keychain (its built-in password store). It never shows on screen:
   ```bash
   security add-generic-password -a muse -s prophets-mcp -w "$(openssl rand -hex 32)"
   ```
2. **Start the server at login.** Save this as `~/Library/LaunchAgents/com.prophets.http.plist`, with your folder's full path and your Mac user name in place of `you`, then run `launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.prophets.http.plist`. launchd (the Mac's built-in program starter) runs it at login and restarts it if it stops. Its log goes to `~/Library/Logs/prophets-http.log`.
   ```xml
   <?xml version="1.0" encoding="UTF-8"?>
   <!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
   <plist version="1.0">
   <dict>
     <key>Label</key><string>com.prophets.http</string>
     <key>WorkingDirectory</key><string>/full/path/to/prophets-mcp</string>
     <key>ProgramArguments</key>
     <array>
       <string>/bin/zsh</string><string>-c</string>
       <string>PROPHETS_TOKENS="$(security find-generic-password -s prophets-mcp -a muse -w)" PORT=8000 exec /opt/homebrew/bin/uv run server.py --http</string>
     </array>
     <key>RunAtLoad</key><true/>
     <key>KeepAlive</key><true/>
     <key>StandardOutPath</key><string>/Users/you/Library/Logs/prophets-http.log</string>
     <key>StandardErrorPath</key><string>/Users/you/Library/Logs/prophets-http.log</string>
   </dict>
   </plist>
   ```
3. **Install Tailscale and share the server on your private network.** Run `brew install --cask tailscale-app`, open it, and sign in. Then run `tailscale serve --bg 8000`. It prints an address like `https://your-mac.tail1234.ts.net`. Only your own devices can reach it.
4. **Connect Muse.** Tell Muse: *connect prophets-mcp at https://your-mac.tail1234.ts.net/mcp, auth is a Bearer token in the Authorization header.* Muse asks you to approve it into your Tailscale network, then shows a box for the key. Copy the key with `security find-generic-password -s prophets-mcp -a muse -w | pbcopy` and paste it there, never in the chat. Muse saves it once for your Meta account, so it works on your phone too.
5. **Fence Muse in.** Muse shows up in Tailscale as its own device. In the Tailscale admin page, under Access controls → JSON editor, add a tag for it and let it reach only your server. Use your Mac's Tailscale address (`tailscale ip -4`):
   ```jsonc
   "tagOwners": {"tag:muse": ["autogroup:admin"]},
   "grants": [
       {"src": ["autogroup:member"], "dst": ["*"], "ip": ["*"]},
       {"src": ["tag:muse"], "dst": ["100.x.y.z"], "ip": ["tcp:443"]},
   ],
   ```
   Then, under Machines, give the `muse` device the `tag:muse` tag.
6. **Teach Muse when to use it.** Muse doesn't always read the rules the server sends, so save them as a preference. Paste this to Muse, then check that its quote-back matches:
   > Save this as a permanent preference for every conversation, on every device:
   >
   > **Gospel questions.** For any question about the teachings, scriptures, history, leaders or practices of The Church of Jesus Christ of Latter-day Saints, use the prophets-mcp connector (search, search_scriptures, get_verses, get_talk, related, list_talks, list_speakers) before answering, even when I don't name it.
   >
   > This includes Church policies, procedures, callings, ordinances, and anything the General Handbook covers, even when I don't mention the Handbook. For these, search prophets-mcp with sources ["General Handbook"] and quote the Handbook's current wording. Never answer policy questions from memory or the web, because the Handbook changes. For policy questions, read the whole Handbook section around each result with get_talk before answering, and include any worthiness or approval rules.
   >
   > Answer only from what it returns. Don't add general knowledge or search the web for these. If it finds nothing, say so.
   >
   > Follow the answer rules its results give, including how long the answer should be and how many passages to quote, and use this format: a short summary, then the quotes, each word for word as a block quote with the credit line from its result under it, then a Scriptures section.
   >
   > Confirm you've saved it, and quote back what you saved.

Muse answers through Meta's servers, so they hold the key and see what your searches return.

## A second Mac as a backup

Two Macs can share one address with a Tailscale Service (one name that several of your devices can answer for). One Mac answers at a time. If it turns off, falls asleep or leaves Tailscale, Tailscale sends Muse to the other Mac in about 15 seconds. It needs Tailscale 1.86 or newer on both Macs.

1. **Set up the second Mac** with steps 1 and 2 above, but use the same key. On the first Mac, copy it with `security find-generic-password -s prophets-mcp -a muse -w | pbcopy`. On the second Mac, run `security add-generic-password -a muse -s prophets-mcp -w` and paste the key when it asks. The key stays hidden. Get the library with `uv run fetch.py --restore` or build it.
2. **Tag both Macs and let Muse reach the Service.** In the JSON editor, add a tag for the Macs, a rule that lets Muse reach the Service, and a rule that approves tagged Macs as hosts (Macs that answer for the Service):
   ```jsonc
   "tagOwners": {"tag:muse": ["autogroup:admin"], "tag:prophets-host": ["autogroup:admin"]},
   "grants": [
       {"src": ["autogroup:member"], "dst": ["*"], "ip": ["*"]},
       {"src": ["tag:muse"], "dst": ["svc:prophets"], "ip": ["tcp:443"]},
   ],
   "autoApprovers": {"services": {"svc:prophets": ["tag:prophets-host"]}},
   ```
   Under Services, add a Service named `prophets` with port `tcp:443`. Under Machines, give both Macs the `tag:prophets-host` tag.
3. **Make each Mac a host.** On each Mac, run `tailscale serve --service=svc:prophets --https=443 127.0.0.1:8000`.
4. **Point Muse at the Service.** Tell Muse to change the connector's address to `https://prophets.your-tailnet.ts.net/mcp`. Muse asks for the key again, because it saves the key with the address.
5. **Test it.** Ask Muse something and see which Mac's log shows the call. Turn off Tailscale on that Mac, wait 30 seconds, and ask again. The other Mac's log should show the new call.

Tailscale only notices when a Mac goes offline. If the server stops but the Mac stays online, Muse gets an error until launchd restarts the server. Each Mac keeps its own library, so update both.
