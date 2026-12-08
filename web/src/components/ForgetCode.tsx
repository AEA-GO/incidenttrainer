import { useNavigate } from "react-router";
import { forgetCode } from "../lib/invite";

// The code is remembered in this browser, so the pages where the player uses it offer a
// way to remove it (a shared computer, or a different code).
export function ForgetCode({ disabled = false }: { disabled?: boolean }) {
  const navigate = useNavigate();

  function forget() {
    forgetCode();
    navigate("/"); // the invite box
  }

  return (
    <button
      type="button"
      onClick={forget}
      disabled={disabled}
      className="cursor-pointer underline hover:text-text disabled:cursor-default disabled:opacity-50"
    >
      Forget this code
    </button>
  );
}
