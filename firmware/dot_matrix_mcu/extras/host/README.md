These deterministic Windows-host tests include the production sketch source. Stubs replace only the clock, Bridge and matrix driver. Arduino packaging ignores extras/. Command (from this directory, with a C++17 compiler):

    $env:TEMP=$PWD.Path; $env:TMP=$PWD.Path; $env:TMPDIR=$PWD.Path
    g++ -save-temps=obj -std=c++17 -Wall -Wextra -pedantic -I. contract.cpp -o contract.exe
    .\contract.exe

This does not prove hardware operation, orientation, or brightness.