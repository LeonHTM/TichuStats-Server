<h1>
  <img src="https://tichustats.app/static/tichustats/TichuStatsIconV5-iOS-Default-128@1x.png" width="40" height="40" align="top">
  TichuStats Server
</h1>

This is the server behind [TichuStats](https://github.com/LeonHTM/TichuStats-iOS), the ultimate companion app for the popular card game Tichu. It contains the server logic that talks to the clients, as well as an admin web page.

## Features
- **Data storage:** stores data in a MySQL database and makes it accessible to clients via routes
- **History and statistics:** keeps the history of games, statistics and Elo ratings across 5 different timeframes, delivered according to the user’s time zone
- **Profile images:** stores users’ profile pictures
- **Admin access:** hosts web pages for administration, which can use some of the routes designed for the client
- **Notifications:** handles notifications
- **Passkeys:** handles passkeys

## Code Structure
Everything runs in `tichuServer.py`, which also hosts the most important routes. The rest of the code is split into:

| Folder | Contents |
| --- | --- |
| `Logic` | Classes and calculations for profiles, games, rounds, passkeys and notifications |
| `Routes` | Routes accessible by the client and the admin page |
| `Static` | Images and CSS for the web pages |
| `Templates` | HTML pages |
| `Uploads` | Users’ profile images |

## Configuration
If you want to know more about `Config.py`, [contact me](mailto:leon@tichu.dev).

## Related Repositories
- [iOS Client](https://github.com/LeonHTM/TichuStats-iOS)
- [Marketing Site](https://github.com/LeonHTM/tichustats.app)

## Support
If you are having problems or want to give feedback, contact us at [leon@tichu.dev](mailto:leon@tichu.dev).

## Rights
Tichu is a card game published by the Swiss publisher [Fata Morgana](https://fatamorgana.ch), which owns the rights to the name “Tichu” and everything around the brand.

---

*AI assistance was used in this project.*
