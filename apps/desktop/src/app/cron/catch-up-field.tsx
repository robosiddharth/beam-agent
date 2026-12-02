import { Field, FieldHint } from '@/components/ui/field'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'

import { CATCH_UP_CHOICES, type CatchUpChoice } from './run-control'

const CATCH_UP_LABELS: Record<CatchUpChoice, string> = {
  default: 'Follow global setting',
  run: 'Run missed job on startup',
  skip: 'Skip missed runs'
}

/** Cron editor: what happens to the runs a job missed while Beam was not running. */
export function CatchUpField({
  onChange,
  value
}: {
  onChange: (value: CatchUpChoice) => void
  value: CatchUpChoice
}) {
  return (
    <Field htmlFor="cron-catch-up" label="Missed runs">
      <Select onValueChange={next => onChange(next as CatchUpChoice)} value={value}>
        <SelectTrigger className="h-9 rounded-md" id="cron-catch-up">
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          {CATCH_UP_CHOICES.map(choice => (
            <SelectItem key={choice} value={choice}>
              {CATCH_UP_LABELS[choice]}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
      <FieldHint>Choose whether missed scheduled runs should catch up when Beam starts.</FieldHint>
    </Field>
  )
}
