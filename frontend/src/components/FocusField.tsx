import { useEffect, useRef, type ComponentProps } from "react";
import { TextField } from "pixelkit";

/** A text field that takes the keyboard when its dialog opens. */
export default function FocusField(props: ComponentProps<typeof TextField>) {
  const field = useRef<HTMLInputElement>(null);
  useEffect(() => {
    field.current?.focus();
    field.current?.select();
  }, []);
  return <TextField {...props} ref={field} />;
}
