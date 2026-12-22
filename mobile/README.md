# Mushana Cooperative mobile app

The first Expo app flow includes username/password login, secure token storage, and a member dashboard with main account balance and projects. It uses the existing Django API.

## Test on a phone with the local Django server

1. Connect the phone and computer to the same trusted Wi-Fi network. Install **Expo Go** from the App Store or Google Play.
2. Find the computer's Wi-Fi/LAN IPv4 address (on macOS, run `ipconfig getifaddr en0`; if that returns nothing, check the active Wi-Fi interface in System Settings).
3. In this directory, create `.env.local` from `.env.example` and set `EXPO_PUBLIC_API_BASE_URL` to `http://<computer-ip>:8000`, for example `http://192.168.1.25:8000`. Do not use `localhost` on a physical phone: that points to the phone itself.
4. From the repository root, start Django so it listens on the network interface:

   ```sh
   source .venv/bin/activate
   python manage.py runserver 0.0.0.0:8000
   ```

5. Add the computer's LAN IP to the `ALLOWED_HOSTS` value in the local Django `.env` if it is not already allowed, for example `ALLOWED_HOSTS=127.0.0.1,localhost,192.168.1.25`. Restart Django after changing it.
6. In `mobile/`, install packages with `npm install`, then start Expo with `npx expo start --lan`.
7. Scan the QR code with Expo Go (iPhone Camera or Android Expo Go). Sign in using an existing member account.

Keep both servers running and the phone on the same Wi-Fi. A VPN, guest Wi-Fi isolation, or computer firewall can prevent the phone from reaching the Django server. The app's dashboard can be pulled down to refresh.

For an Android emulator, use `http://10.0.2.2:8000`; for an iOS simulator, `http://localhost:8000` is usually suitable. Physical phones need the computer's LAN IP. The development API uses plain HTTP; use HTTPS for any public or production deployment.
