# iPhone handoff setup

Create the two shortcuts below by hand, using the exact names. The backend supplies a link to an installed shortcut. Only the user’s iPhone can open it. [Apple documents the shortcut URL format and text input](https://support.apple.com/en-ae/guide/shortcuts/apd624386f42/ios).

## Buddy Offer

1. In Shortcuts tap **+** and name the shortcut **Buddy Offer**.
2. Add **Show Alert** with the **Shortcut Input** variable in its text. Leave Cancel enabled. Add **Open URLs** and set its input explicitly to **Shortcut Input**. The input is the HTTPS retailer URL. Check its domain before continuing.
3. From Expo, after confirmation, open the returned handoff. Verify the exact style, size, availability and final price on the retailer page. Tap **Add to Bag** there yourself. If Shortcuts is unavailable, offer a separate tap on the validated retailer listing in the comparison.

Opening a product page cannot establish whether a retailer accepted a cart change. Do not mark an item as added based on a link opening.

## Buddy Daily

1. Create **Buddy Daily** in Shortcuts. Add **Text** containing “Daily check-in at [Shortcut Input] India time. Review the schedule on this phone.” Insert the magic variable in place of the brackets. Add **Show Result** using the text.
2. The backend passes only a 24-hour time such as `17:00`. The handoff previews the time. Keep names, phone numbers and message content out of the URL. Confirm that the phone is on India time or convert the proposed time to the phone’s local time before scheduling.
3. For a personal reminder, open **Reminders → New Reminder → Details**. Choose a generic title, set the start date and time, then choose **Repeat → Daily**. Verify the next occurrence. [Apple’s recurring reminder instructions](https://support.apple.com/en-euro/guide/iphone/iphec7a1de82/ios).

### Optional WhatsApp workflow

For a message instead of a local reminder, create a separate shortcut called **Daily Check-in**. Search Shortcuts for the installed WhatsApp app’s send-message action. If available, choose the recipient and edit the neutral check-in message locally. Keep user confirmation enabled and verify the recipient before sending. If unavailable, use the personal reminder above and open WhatsApp manually. The backend neither sends messages nor installs automations.

In **Shortcuts → Automation → +**, select **Time of Day**, choose the desired local time and **Daily**, then choose **Run After Confirmation** where available. Select **Daily Check-in** or add **Run Shortcut** pointing to it. Review the schedule, save it and check for an existing automation before making another. App actions and lock-screen requirements can vary. Verify the trigger using a **Show Result** action first. Edit or remove the automation directly on the phone if plans change. See [Apple’s automation setup](https://support.apple.com/guide/shortcuts/add-automations-apdfbdbd7123/ios) and [daily triggers](https://support.apple.com/en-ke/guide/shortcuts/apd932ff833f/ios).

## Expo integration

Use the authenticated API’s confirmed handoff. Show a review button with the instructions. Open the URL once on a user tap. Do not replay this on refresh, retries, or app resume.

```ts
import * as Linking from 'expo-linking'

export async function openHandoff(h: { url: string, shortcut_name: string }) {
  if (!['Buddy Daily', 'Buddy Offer'].includes(h.shortcut_name)) {
    throw new Error('Unknown shortcut')
  }
  const prefix = 'shortcuts://run-shortcut?name=' +
    encodeURIComponent(h.shortcut_name) + '&input=text&text='
  if (!h.url.startsWith(prefix) || /[&#]/.test(h.url.slice(prefix.length))) {
    throw new Error('Unexpected handoff URL')
  }
  await Linking.openURL(h.url)
  return 'handoff_requested'
}
```

Catch failures and present manual setup or the retailer link. A resolved promise means iOS accepted a request to open Shortcuts. It cannot verify that the named shortcut exists or that the action finished. Inspect the destination manually. [Expo’s linking guide](https://docs.expo.dev/linking/into-other-apps/) explains why a custom-scheme availability check can fail in Expo Go.
