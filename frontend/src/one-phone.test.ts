import { expect, test } from "vitest";
import { isOnePhone } from "./one-phone";

// The same cases as test_one_phone_has_one_form of the server.
test.each([
  "0901 234 567", "+84 (0)901-234-567", "0084901234567", "0841 234 567", "+84841234567", "٠٩٠١٢٣٤٥٦٧",
  "\u202d0901\u00a0234\u2011567\u202c", "024 3825 1234", "+1 (415) 555-2671", "+901234567",
])("%s is one phone number", (typed) => expect(isOnePhone(typed)).toBe(true));

test.each([
  "", "123", "abc", "0901234567 #2", "0901234567 2", "0901234567 / 0907654321", "0901234567 0907654321", "0901234567 ext 5",
  "+84 0901234567 +", "+84 12", "0901", "4155552671", "²³",
])("%s is not one phone number", (typed) => expect(isOnePhone(typed)).toBe(false));
