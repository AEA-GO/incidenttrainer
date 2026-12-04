import { useNavigate } from "react-router";
import { forgetCode } from "../lib/invite";

// The code is remembered in this browser, so the pages where the player uses it offer a
// way to remove it (a shared computer, or a different code).
export function ForgetCode() {
  const navigate = useNavigate();

  function forget() {
    forgetCode();
    navigate("/"); // the invite box
  }

  return (
    <button type="button" onClick={forget} className="cursor-pointer underline hover:text-text">
      Forget this code
    </button>
  );
}
