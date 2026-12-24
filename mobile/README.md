# ترباس — تطبيق الجوال (Expo)

One codebase for iPhone and Android (Expo SDK 58, Expo Router, TypeScript). Arabic, right-to-left.

Screens: phone + SMS code login, car profile (make → model → generation, cylinders, fuel), home with industrial
area and the 5 sections and offers box, workshop services with prices across workshops (sort by price/rating,
"fits my car"), parts/tires/batteries/oils with filters, order confirmation (delivery option, points redemption),
order page with chat, 3-axis review and warranty review, my orders, account (points, tier, cars, logout, delete account).

```bash
npm install
EXPO_PUBLIC_API_URL=http://<your-computer-ip>:8000 npx expo start   # open in Expo Go
npm run typecheck
```
Store builds use EAS (`npx eas-cli@latest build`), which needs an Expo account. Bundle id `sa.terbas.app` is a placeholder.
Card payments (Apple Pay, Tamara, Tabby) show as "قريباً" until the payment gateway is chosen.
