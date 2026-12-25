import { Redirect } from "expo-router";

// Unknown address (e.g. the browser demo opened under another path): start from the beginning.
export default function NotFound() {
  return <Redirect href="/" />;
}
