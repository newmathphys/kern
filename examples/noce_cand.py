def number_of_substrings(str: str) -> int:
    """
	Write a python function to count the number of non-empty substrings of a given string.
	"""
    count = 0
    for i in range(len(str)):
        for j in range(i, len(str)):
            if str[i:j+1] != "":
                count += 1
    return count

