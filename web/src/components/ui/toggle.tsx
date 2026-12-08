"use client"

import { Toggle as TogglePrimitive } from "@base-ui/react/toggle"
import { cva, type VariantProps } from "class-variance-authority"
import { cn } from "@/lib/utils"

const toggleVariants = cva(
  // A segment of a segmented control: hover lifts the text only; the pressed segment is a raised stone tile.
  "group/toggle inline-flex items-center justify-center gap-1 rounded-[6px] text-body-s font-medium whitespace-nowrap text-ink-3 transition-[background-color,color,box-shadow,transform] duration-150 select-none hover:text-snow active:scale-[0.97] motion-reduce:scale-none! disabled:pointer-events-none disabled:opacity-45 aria-pressed:bg-lift aria-pressed:text-snow aria-pressed:shadow-[inset_0_1px_0_rgb(255_245_230/0.06),0_1px_2px_rgb(0_0_0/0.35)] data-[pressed]:bg-lift data-[pressed]:text-snow data-[pressed]:shadow-[inset_0_1px_0_rgb(255_245_230/0.06),0_1px_2px_rgb(0_0_0/0.35)] [&_svg]:pointer-events-none [&_svg]:shrink-0 [&_svg:not([class*='size-'])]:size-4",
  {
    variants: {
      variant: {
        default: "bg-transparent",
        outline: "border border-input bg-transparent",
      },
      size: {
        default:
          "h-8 min-w-8 px-2.5 has-data-[icon=inline-end]:pr-2 has-data-[icon=inline-start]:pl-2",
        sm: "h-7 min-w-7 px-2.5 has-data-[icon=inline-end]:pr-1.5 has-data-[icon=inline-start]:pl-1.5 [&_svg:not([class*='size-'])]:size-3.5",
        lg: "h-9 min-w-9 px-2.5 has-data-[icon=inline-end]:pr-2 has-data-[icon=inline-start]:pl-2",
      },
    },
    defaultVariants: {
      variant: "default",
      size: "default",
    },
  }
)

function Toggle({
  className,
  variant = "default",
  size = "default",
  ...props
}: TogglePrimitive.Props & VariantProps<typeof toggleVariants>) {
  return (
    <TogglePrimitive
      data-slot="toggle"
      className={cn(toggleVariants({ variant, size, className }))}
      {...props}
    />
  )
}

export { Toggle, toggleVariants }
