# forms

The shared form builder and form renderer: question types, conditions, sections, files and quizzes.

## Screens

Main components: `QuizDesk`, `ConditionEditor`, `CustomAnswersView`, `CustomFormBuilder`, `CustomFormFields`,
`ExtraQuestionEditor`, `ExtraQuestionInput`, `FileInput`, `FormBuilderV2`, `FormSectionHeading`, `FormV2Fields`,
`ItineraryInput`, `MemberQuizzes`, `MinorAmountInput`. 11 smaller components sit beside them.

## Routes

None of its own; other screens render its components.

## API and query keys

- API modules: `quizApi.ts`.
- Shared helpers: `isSurfaceOff`, `memberRequest`, `staffRequest`.
- `queryKey` roots: `name`.

## Who can see it

No route of its own. The builder is used in staff screens and the fields in public and member forms.
