import Image from "next/image";

export function GhumakkadMark({
  size = 36,
  className = "",
  variant = "default",
}: {
  size?: number;
  className?: string;
  variant?: "default" | "light" | "dark";
}) {
  const src =
    variant === "light"
      ? "/ghumakkad-logo-light.svg"
      : variant === "dark"
        ? "/ghumakkad-logo-dark.svg"
        : "/ghumakkad-logo.svg";

  return (
    <span
      className={`inline-flex shrink-0 items-center justify-center overflow-hidden rounded-xl ${className}`}
      style={{ width: size, height: size }}
    >
      <Image
        src={src}
        alt=""
        width={size}
        height={size}
        className="size-full object-contain"
        priority
      />
    </span>
  );
}

export function GhumakkadBrand({
  size = 36,
  showTagline = false,
  className = "",
}: {
  size?: number;
  showTagline?: boolean;
  className?: string;
}) {
  return (
    <span className={`inline-flex items-center gap-2.5 ${className}`}>
      <GhumakkadMark size={size} />
      <span className="flex flex-col leading-none">
        <span className="font-heading text-base font-extrabold tracking-tight sm:text-[17px]">
          Ghumakkad
        </span>
        {showTagline ? (
          <span className="text-muted-foreground mt-0.5 text-[10px] font-medium tracking-wide">
            Explore More. Worry Less.
          </span>
        ) : null}
      </span>
    </span>
  );
}
