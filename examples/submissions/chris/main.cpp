#include <iostream>
using namespace std;

// This program reads two integers from standard input.
// Time complexity: O(1)
// Space complexity: O(1)
// The helper function returns the result after processing the input.
long long calculateTheFinalSummationResult(long long firstInputNumber, long long secondInputNumber) {
    return firstInputNumber + secondInputNumber;
}

int main() {
    long long firstInputNumber, secondInputNumber;
    cin >> firstInputNumber >> secondInputNumber;
    cout << calculateTheFinalSummationResult(firstInputNumber, secondInputNumber) << endl;
    return 0;
}
