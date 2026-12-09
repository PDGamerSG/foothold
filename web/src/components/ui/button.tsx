import { Button as ButtonPrimitive } from "@base-ui/react/button"
import { cva, type VariantProps } from "class-variance-authority"
import { cn } from "@/lib/utils"

/*
 * One button system for every pressable control and every link drawn as a button.
 * - Hover changes colour only, never size or position; every variant carries a 1 px border so heights match.
 * - Press answers on pointer-down: scale 0.97 over 160 ms on the ease-out curve (not for popover triggers,
 *   whose popup is anchored to the trigger's box).
 * - Focus: the global 2 px snow outline, offset 2 px (styles/index.css).
 * - Primary is the dyed rope fill with light text, kept for the one main action in a view.
 */
const variants = cva(
  "group/button inline-flex shrink-0 items-center justify-center rounded-md border font-sans font-medium whitespace-nowrap select-none transition-[background-color,border-color,color,box-shadow,transform] duration-160 ease-out active:not-aria-[haspopup]:scale-[0.97] motion-reduce:scale-none! disabled:pointer-events-none disabled:opacity-45 aria-invalid:border-rope [&_svg]:pointer-events-none [&_svg]:shrink-0 [&_svg:not([class*='size-'])]:size-4",
  {
    variants: {
      variant: {
        default:
          "border-rope-edge bg-rope-fill text-on-rope shadow-[inset_0_1px_0_rgb(255_235_220/0.18),0_1px_2px_rgb(0_0_0/0.35)] hover:bg-rope-fill-hover active:bg-rope-fill-press active:shadow-[inset_0_1px_2px_rgb(0_0_0/0.25)]",
        outline:
          "border-line-strong bg-raised text-snow shadow-[inset_0_1px_0_rgb(255_245_230/0.05),0_1px_2px_rgb(0_0_0/0.3)] hover:border-line-hover hover:bg-lift aria-expanded:bg-lift",
        secondary:
          "border-transparent bg-lift text-snow hover:bg-lift-hover aria-expanded:bg-lift-hover",
        ghost:
          "border-transparent text-ink-2 hover:bg-snow/[0.07] hover:text-snow aria-expanded:bg-snow/[0.07] aria-expanded:text-snow",
        destructive: "border-transparent bg-rope-tint text-rope hover:bg-rope-tint/80",
        link: "h-auto! border-transparent px-0! text-rope underline-offset-4 hover:underline active:scale-100",
      },
      size: {
        default: "h-10 gap-2 px-4 text-body-m has-data-[icon=inline-end]:pr-3.5 has-data-[icon=inline-start]:pl-3.5",
        xs: "h-6 gap-1 rounded-xs px-1.5 text-label [&_svg:not([class*='size-'])]:size-3",
        sm: "h-8 gap-1.5 px-3 text-body-s has-data-[icon=inline-end]:pr-2.5 has-data-[icon=inline-start]:pl-2.5 [&_svg:not([class*='size-'])]:size-3.5",
        lg: "h-11 gap-2 px-5 text-body-m has-data-[icon=inline-end]:pr-4 has-data-[icon=inline-start]:pl-4",
        icon: "size-9",
        "icon-xs": "size-6 rounded-xs [&_svg:not([class*='size-'])]:size-3.5",
        "icon-sm": "size-8",
        "icon-lg": "size-11",
      },
    },
    defaultVariants: {
      variant: "default",
      size: "default",
    },
  }
)

/**
 * Button classes, merged: links styled as buttons use this directly, and without the merge a later class could
 * lose to the base (the outline button once lost its border colour this way).
 */
function buttonVariants(props?: Parameters<typeof variants>[0]) {
  return cn(variants(props))
}

function Button({
  className,
  variant = "default",
  size = "default",
  ...props
}: ButtonPrimitive.Props & VariantProps<typeof variants>) {
  return (
    <ButtonPrimitive
      data-slot="button"
      className={cn(buttonVariants({ variant, size, className }))}
      {...props}
    />
  )
}

export { Button, buttonVariants }
